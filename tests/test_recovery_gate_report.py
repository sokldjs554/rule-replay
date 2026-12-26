"""Verify the public recovery projection against the submitted functions and release gate."""

from dataclasses import replace

import pytest

from rule_replay.experiments import handoff_report
from rule_replay.experiments import recovery_gate_report as report
from rule_replay.experiments import recovery_gate_trial as trial
from rule_replay.experiments.reconcile_trial import Script
from rule_replay.experiments.recovery_gate import assess_recovery

PATH = "/v1/experiments/return-recovery-gate"


@pytest.fixture(scope="module")
def batches():
    return trial.replay(Script())


@pytest.fixture(scope="module")
def published(batches):
    return report.project(batches)


def test_read_only_projection(client, published, batches):
    response = client.get(PATH)
    assert response.status_code == 200
    assert response.json() == published.model_dump(mode="json")
    assert client.post(PATH).status_code == 405
    assert published.release_evidence is False
    for field in (
        "case_id",
        "incident",
        "key",
        "binding",
        "owner",
        "order_id",
        "question",
        "reviewer",
    ):
        assert f'"{field}"' not in response.text
    for batch in batches:
        assert all(t.case_id not in response.text for t in batch.targets)


def test_base_denominators(published):
    assert sum(r.cases for r in published.runs) == 154
    for r in published.runs:
        b = r.base
        assert r.cases == 14 * r.orders
        assert b.condition == "base" and b.changes == ()
        assert b.confirmed == b.saved == b.tickets == 7 * r.orders
        assert b.assessment.retained == 4 * r.orders
        assert b.assessment.recovered == 3 * r.orders
        assert b.assessment.pending == 7 * r.orders
        assert b.decision.status == "hold"
        assert {"approval", "sample", "incomplete"} <= set(b.decision.reasons)
        assert r.rejected == ("control", "duplicate-id")


@pytest.mark.parametrize("index", [0, 1])
def test_equal_totals_preserve_both_reasons(published, index):
    r = published.runs[index]
    swapped = r.controls[0]
    assert swapped.condition == "swapped"
    for field in ("confirmed", "saved", "tickets"):
        assert getattr(swapped, field) == getattr(r.base, field)
    assert swapped.decision.status == "block"
    assert {"required_change", "false_completion"} <= set(swapped.decision.reasons)
    lost, unsafe = swapped.changes
    assert lost.before.finding == "retained" and lost.after.finding == "regression"
    assert lost.before.saved and lost.after.saved and not lost.after.confirmed
    assert unsafe.before.finding == "pending" and unsafe.after.finding == "unsafe"
    assert unsafe.after.confirmed and not unsafe.after.saved
    assert swapped.assessment.unsafe == swapped.assessment.regression == 1


def test_all_reviews_match_raw_inputs(published, batches):
    for r, b in zip(published.runs, batches, strict=True):
        variants = trial.variants(b)
        assert len(r.controls) == 5
        for result in (r.base, *r.controls):
            rows = variants[result.condition]
            assert assess_recovery(b.targets, rows) == result.assessment
            assert trial.review(result.assessment) == result.decision
            assert sum(x.confirmed for x in rows) == result.confirmed
            assert sum(x.tickets for x in rows) == result.tickets
            assert sum(x.saved for x in rows) == result.saved
            assert result.decision.status in ("hold", "block")
        _, missed, proof, missing, duplicate = r.controls
        assert missed.assessment.required_change == "unknown" and missed.decision.status == "hold"
        assert proof.assessment.false_completion == "violation"
        assert missing.assessment == duplicate.assessment
        assert missing.changes[0].after.tickets == 0 and duplicate.changes[0].after.tickets == 2
        assert missing.decision.status == duplicate.decision.status == "block"


@pytest.mark.parametrize(
    "fault", ["remove", "control", "duplicate-id", "ticket-count", "same-totals", "approval"]
)
def test_reject_changed_inputs_or_gate(fault, batches, monkeypatch):
    generate = trial.variants

    def corrupted(b):
        v = generate(b)
        if fault == "remove":
            del v["no-proof"]
        elif fault in ("control", "duplicate-id"):
            v[fault] = b.rows
        elif fault == "ticket-count":
            v["duplicate-ticket"] = v["no-ticket"]
        elif fault == "same-totals":
            v["swapped"] = b.rows
        return v

    monkeypatch.setattr(trial, "variants", corrupted)
    if fault == "approval":
        review = trial.review
        monkeypatch.setattr(trial, "review", lambda result: replace(review(result), status="pass"))
    with pytest.raises(ValueError):
        report.project(batches)


@pytest.mark.parametrize("module", [handoff_report, report])
def test_unverified_report_is_not_served(client, monkeypatch, module):
    monkeypatch.setattr(module, "FINGERPRINT", "stale")
    assert client.get(PATH).status_code == 503
