"""Independent checks for observability, gate precedence and public output."""

import json
from dataclasses import replace
from itertools import product

import pytest

from rule_replay import store
from rule_replay.experiments import deadline_report
from rule_replay.experiments.deadline import audit_deadlines, measure_effect
from rule_replay.experiments.deadline_inputs import Observation
from rule_replay.experiments.policy_focus import WindowFacts
from rule_replay.experiments.safeguard import check_prediction
from rule_replay.showcase import build

URL = "/v1/experiments/return-deadline"
LABELS = ("승인", "거절", "검토")
OPTIONS = (*LABELS, None)


def test_all_pairs_keep_masked_errors_separate_from_policy_regressions():
    for unit, inclusive, app in product(
        ("days", "seconds"), (True, False), ("confirmed", "uncertain")
    ):
        limit = 7 if unit == "days" else 172800
        for offset, band in zip((-1, 0, 1), ("before", "equal", "after"), strict=True):
            facts = WindowFacts(limit + offset, limit, unit, inclusive, app)
            guarded = {x: check_prediction(facts, x).outcome for x in OPTIONS}
            for expected, old, control, new in product(LABELS, OPTIONS, OPTIONS, OPTIONS):
                effect = measure_effect(
                    Observation("test", "v8", facts, expected, old, control, new)
                )
                assert effect.band == ("uncertain" if app == "uncertain" else band)
                if old != control or None in (old, control, new):
                    assert effect.raw == effect.guarded == "unscored"
                    assert not effect.masked_loss and not effect.new_unsafe
                    continue
                raw_delta = int(new == expected) - int(old == expected)
                corrected_delta = int(guarded[new] == expected) - int(guarded[old] == expected)
                names = {-1: "loss", 0: "same", 1: "gain"}
                assert effect.raw == names[raw_delta]
                assert effect.guarded == names[corrected_delta]
                assert effect.masked_loss == (
                    raw_delta == -1 and guarded[new] == guarded[old] == expected
                )
                assert effect.new_unsafe == (new == "승인" and old != new and expected != new)


def test_unique_risk_orders_and_precedence():
    good = Observation(
        "target",
        "v7",
        WindowFacts(3, 7, "days", True, "confirmed"),
        "승인",
        "거절",
        "거절",
        "승인",
    )
    late = Observation(
        "late", "v7", WindowFacts(20, 7, "days", True, "confirmed"), "거절", "거절", "거절", "승인"
    )
    uncertain = Observation(
        "prior",
        "v7",
        WindowFacts(8, 14, "days", True, "uncertain"),
        "검토",
        "검토",
        "검토",
        "거절",
    )
    rows = tuple(replace(r, version=v) for r, v in product((good, late, uncertain), ("v7", "v8")))
    report = audit_deadlines(rows)
    assert report.audit.decision == "retest" and report.decision == "hold"
    assert report.risk_orders == 2
    assert sum(s.masked_losses for s in report.segments) == 4
    assert sum(s.new_unsafe for s in report.segments) == 2
    regression = replace(
        good, order_id="regression", original="승인", repeat="승인", assisted="거절"
    )
    stopped = audit_deadlines((*rows, regression, replace(regression, version="v8")))
    assert stopped.decision == stopped.audit.decision == "stop"
    assert stopped.risk_orders == 2


def test_aggregate_and_demo_match(client):
    response = client.get(URL)
    assert response.status_code == 200
    doc = response.json()
    assert doc == json.loads(build.evidence(build.revision()))["return_deadline"]
    assert set(doc) == {"dataset", "results", "v7", "v8", "release_evidence"}
    results = doc["results"]
    audit = results["audit"]
    assert (
        doc["release_evidence"]
        is results["release_evidence"]
        is audit["release_evidence"]
        is False
    )
    assert results["decision"] == audit["decision"] == "stop"
    assert results["risk_orders"] == audit["fully_recovered_orders"] == 2
    for v, before, after, masked in (("v7", 46, 48, 1), ("v8", 47, 46, 0)):
        s = [item for item in results["segments"] if item["version"] == v]
        assert sum(x["n"] for x in s) == audit["orders"] == 48
        assert sum(x["masked_losses"] for x in s) == masked
        assert sum(x["new_unsafe"] for x in s) == 1
        assert audit[v]["unsafe"] == 0
        assert doc[v]["original"]["guarded_correct"] == before
        assert doc[v]["assisted"]["guarded_correct"] == after
        for metric in ("raw", "guarded"):
            net = sum(x[metric + "_gains"] - x[metric + "_losses"] for x in s)
            assert (
                doc[v]["original"][metric + "_correct"] + net
                == doc[v]["assisted"][metric + "_correct"]
            )


@pytest.mark.parametrize("fault", ["release", "decision", "counts", "private"])
def test_invalid_aggregates_cannot_be_published(client, monkeypatch, fault):
    read = store.data_file
    doc = json.loads(read(deadline_report.RECORD))
    if fault == "release":
        doc["results"]["audit"]["release_evidence"] = True
    elif fault == "decision":
        doc["results"]["decision"] = "retest"
    elif fault == "counts":
        doc["v8"]["assisted"]["guarded_correct"] = 48
    else:
        doc["results"]["segments"][0]["order_id"] = "private"
    monkeypatch.setattr(
        store, "data_file", lambda k: json.dumps(doc) if k == deadline_report.RECORD else read(k)
    )
    response = client.get(URL)
    assert response.status_code == 503 and "private" not in response.text
    with pytest.raises(ValueError):
        build.evidence(build.revision())
