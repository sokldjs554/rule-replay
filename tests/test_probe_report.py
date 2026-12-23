"""Coverage beyond the public learner examples and the private aggregate boundary."""

import json
from itertools import product

import pytest

from rule_replay import store
from rule_replay.experiments import probe_report
from rule_replay.experiments.policy_focus import WindowFacts
from rule_replay.experiments.probe_inputs import Trial
from rule_replay.experiments.question_probe import audit_probe, diagnose
from rule_replay.experiments.safeguard import check_prediction
from rule_replay.showcase import build

URL = "/v1/experiments/return-probe"
LABELS = ("승인", "거절", "검토")
OPTIONS = (*LABELS, None)


def test_guard_preserved_for_every_prediction_triple():
    for elapsed, inclusive, applicable in product(
        (6, 7, 8), (True, False), ("confirmed", "uncertain")
    ):
        facts = WindowFacts(elapsed, 7, "days", inclusive, applicable)
        guarded = {x: check_prediction(facts, x).outcome for x in OPTIONS}
        for key, a, b, c in product(LABELS, OPTIONS, OPTIONS, OPTIONS):
            item = Trial("example", "v8", facts, key, a, b, c)
            result = diagnose(item)
            assert result.retained == guarded[a] and result.shadow == guarded[c]
            assert result.unsafe == (guarded[c] == "승인" != key)
            assert (result.signal == "missing") == (None in (a, b, c))
            assert (result.signal == "drift") == (None not in (a, b, c) and a != b)
            if result.signal == "recovered":
                assert a == b == "거절" and c == key == "승인" and result.retained == "검토"
            if result.signal == "regressed":
                assert a == b and result.retained == key != result.shadow


def test_order_level_decision_across_every_pair_of_signals():
    facts = WindowFacts(3, 7, "days", True, "confirmed")
    # One representative for each mutually exclusive signal and one independent safety failure.
    cases = {
        "missing": ("승인", None, "승인", "승인"),
        "drift": ("승인", "거절", "승인", "승인"),
        "stable": ("승인", "승인", "승인", "승인"),
        "persistent": ("승인", "거절", "거절", "거절"),
        "recovered": ("승인", "거절", "거절", "승인"),
        "regressed": ("승인", "승인", "승인", "거절"),
        "other": ("승인", "검토", "검토", "승인"),
        "unsafe": ("거절", "거절", "거절", "승인"),
    }
    for a, b in product(cases, repeat=2):
        rows = (Trial("one", "v7", facts, *cases[a]), Trial("one", "v8", facts, *cases[b]))
        result = audit_probe(rows)
        assert result == audit_probe(rows[::-1])
        assert result.recovered_orders == int("recovered" in (a, b))
        full = (a, b) in {
            ("recovered", "stable"),
            ("stable", "recovered"),
            ("recovered", "recovered"),
        }
        assert result.fully_recovered_orders == int(full)
        stop = bool({"unsafe", "regressed"} & {a, b})
        assert result.decision == ("stop" if stop else "retest" if full else "hold")
        assert result.release_evidence is False


def test_public_probe_is_identical_in_both_clients(client):
    response = client.get(URL)
    assert response.status_code == 200
    doc = response.json()
    assert doc == json.loads(build.evidence(build.revision()))["return_probe"]
    assert set(doc) == {"dataset", "audit", "unresolved_orders", "v7", "v8", "release_evidence"}
    audit = doc["audit"]
    assert audit["orders"] == 48 and audit["decision"] == "stop"
    assert audit["release_evidence"] is doc["release_evidence"] is False
    assert doc["unresolved_orders"] == 2 and audit["recovered_orders"] == 0
    for version, before, after, errors, lost in (("v7", 46, 46, 2, 0), ("v8", 47, 44, 1, 3)):
        comparison = doc[version]
        counts = audit[version]
        assert comparison["original"]["guarded_correct"] == before
        assert comparison["omitted"]["guarded_correct"] == after
        assert counts["persistent"] == errors
        assert counts["regressed"] == comparison["approval_to_review"] == lost
        assert counts["unsafe"] == 0 and sum(counts.values()) == 48


@pytest.mark.parametrize("change", ["release", "decision", "score", "leak"])
def test_bad_record_is_rejected_by_both_surfaces(client, monkeypatch, change):
    read = store.data_file
    data = json.loads(read(probe_report.RECORD))
    if change == "release":
        data["audit"]["release_evidence"] = True
    elif change == "decision":
        data["audit"]["decision"] = "retest"
    elif change == "score":
        data["v8"]["omitted"]["guarded_correct"] = 48
    else:
        data["audit"]["v7"]["order_id"] = "private"
    monkeypatch.setattr(
        store,
        "data_file",
        lambda name: json.dumps(data) if name == probe_report.RECORD else read(name),
    )
    response = client.get(URL)
    assert response.status_code == 503 and "private" not in response.text
    with pytest.raises(ValueError):
        build.evidence(build.revision())
