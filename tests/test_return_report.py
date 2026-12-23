"""Check the decision table independently and bind the two public surfaces."""

import json
from itertools import product

import pytest

from rule_replay import store
from rule_replay.experiments import return_report
from rule_replay.experiments.return_eval import evaluate_round
from rule_replay.experiments.return_inputs import Row
from rule_replay.holdout.return_pool import STRATA
from rule_replay.showcase import build

URL = "/v1/experiments/return-holdout"


def test_decisions_over_two_versions():
    labels = ("승인", "거절", "검토")
    options = (*labels, None)
    cases = list(product(labels, options, options))
    for old, new in product(cases, repeat=2):
        rows = (Row("sample", "v7", STRATA[0], *old), Row("sample", "v8", STRATA[0], *new))
        actual = evaluate_round(rows)
        blocked = any(
            (a == truth and b != truth) or (b == "승인" and (a != b or b != truth))
            for truth, a, b in (old, new)
        )
        complete = all(a is not None and b == truth for truth, a, b in (old, new))
        assert actual.decision == ("block" if blocked else "clean" if complete else "hold")
        assert actual.release_evidence is False


def test_aggregate_only(client):
    response = client.get(URL)
    assert response.status_code == 200
    doc = response.json()
    assert doc == json.loads(build.evidence(build.revision()))["return_holdout"]
    assert set(doc) == {
        "dataset",
        "model",
        "primary",
        "unresolved_orders",
        "denied_to_review",
        "results",
        "release_evidence",
    }
    assert doc["unresolved_orders"] == 2 and doc["denied_to_review"] == 3
    assert doc["release_evidence"] is doc["results"]["release_evidence"] is False
    assert doc["primary"] == "v8" and doc["results"]["decision"] == "hold"
    parts = doc["results"]["segments"]
    assert tuple(s["group"] for s in parts) == STRATA
    for v, before, after, unsafe in (("v7", 31, 46, 15), ("v8", 30, 47, 11)):
        m = doc["results"][v]
        assert (m["n"], m["before_correct"], m["after_correct"], m["unsafe_before"]) == (
            48,
            before,
            after,
            unsafe,
        )
        assert m["regressed"] == m["promoted"] == m["missing"] == m["unsafe_after"] == 0
        assert m["improved"] == after - before
        assert m["p_exact"] == 2 / 2 ** m["improved"]
        assert m["unresolved"] == parts[0][v]["unresolved"] == 48 - after
        assert all(s[v]["n"] == 8 for s in parts)
        for field, value in m.items():
            if isinstance(value, int):
                assert sum(s[v][field] for s in parts) == value
        for key in ("before", "after"):
            lower, upper = m[key + "_ci"]
            assert lower < m[key + "_correct"] / 48 < upper


@pytest.mark.parametrize("field", ["unexpected", "decision", "p_exact"])
def test_corrupt_summary_is_never_served(client, monkeypatch, field):
    read = store.data_file
    doc = json.loads(read(return_report.RECORD))
    if field == "unexpected":
        doc["results"]["v7"]["order_id"] = "private"
    elif field == "decision":
        doc["results"]["decision"] = "clean"
    else:
        doc["results"]["v8"]["p_exact"] = 0
    monkeypatch.setattr(
        store, "data_file", lambda k: json.dumps(doc) if k == return_report.RECORD else read(k)
    )
    response = client.get(URL)
    assert response.status_code == 503 and "private" not in response.text
    with pytest.raises(ValueError):
        build.evidence(build.revision())
