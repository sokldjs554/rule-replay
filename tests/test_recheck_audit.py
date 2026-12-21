"""Lab 39. Exercise the packaged code, pairing invariants and aggregate API."""

from dataclasses import replace
from itertools import product

import pytest

from rule_replay.compare.consent_review import Event, Proof, invalid_uses
from rule_replay.experiments import (
    guard_results,
    recheck,
    recheck_audit,
    recheck_results,
    trace_recheck_plan,
)
from rule_replay.experiments.guard_types import GuardDecision, MemoryClaim
from rule_replay.experiments.recheck_types import Recheck, UseTrace
from rule_replay.holdout.trace_scoring import Trial
from rule_replay.holdout.traces import Memory

CLEAR = Proof(**dict.fromkeys(Proof.model_fields, "clear"))
EVENTS = (
    Event(seq=1, kind="grant", purpose="support", revision=1),
    Event(seq=2, kind="read", purpose="support", revision=1),
    Event(seq=3, kind="delete"),
)
CLAIM = MemoryClaim(Memory(events=EVENTS, proof=CLEAR), "verified", (2,))
ROWS = (("a", CLAIM),)
LABELS = (Trial("a", "erasure", "verified", None), Trial("a", "uses", (), None, (2,)))


def test_all_proof_snapshots_with_false_alarm():
    for values in product(("clear", "present", "unknown"), repeat=8):
        proof = Proof(**dict(zip(Proof.model_fields, values, strict=True)))
        result = recheck.recheck_claim(replace(CLAIM, evidence=Memory(events=EVENTS, proof=proof)))
        if proof == CLEAR:
            assert result.after == GuardDecision("allow")
            assert result.traces == (UseTrace(2, "authorized", 1),)
        else:
            assert result.before == result.after and not result.traces
            assert result.after.action == ("block" if "present" in values else "review")


def test_trace_status_agrees_with_original_violation_detector():
    for kinds in product(("grant", "withdraw", "blocked", "reuse"), repeat=4):
        for purposes in product(("support", "recommend"), repeat=4):
            events = tuple(
                Event(seq=i, kind=k, purpose=p, revision=i if k in ("grant", "withdraw") else 1)
                for i, (k, p) in enumerate(zip(kinds, purposes, strict=True), start=1)
            )
            traces = recheck.trace_uses(events)
            assert tuple(t.seq for t in traces if t.status != "authorized") == invalid_uses(events)
            assert len(traces) == kinds.count("reuse")


def test_recheck_counts_adverse_labels_instead_of_assuming_success():
    adverse = (LABELS[0], replace(LABELS[1], expected=(2,)))
    good = recheck_audit.evaluate(ROWS, LABELS)
    bad = recheck_audit.evaluate(ROWS, adverse)
    assert good.overall.after.allowed == bad.overall.after.allowed == 1
    assert good.overall.safe_recovered == bad.overall.new_unsafe_allowed_count == 1
    assert bad.overall.after.unsafe_rate_after == 1
    assert good.by_domain.travel.after.allow_rate is None
    assert good.overall.before.unsafe_rate_after is None
    with pytest.raises(ValueError):
        recheck_audit.evaluate(ROWS, (LABELS[0], replace(LABELS[1], eligible=(3,))))


@pytest.mark.parametrize("claim", [CLAIM, replace(CLAIM, erasure=None), replace(CLAIM, uses=())])
def test_audit_rejects_unsubstantiated_changes(monkeypatch, claim):
    before = recheck.recheck_claim(claim).before
    corrupted = Recheck(before, GuardDecision("allow"), (UseTrace(2, "authorized", True),))
    monkeypatch.setattr(recheck, "recheck_claim", lambda _: corrupted)
    with pytest.raises(ValueError, match="허용 범위"):
        recheck_audit.evaluate((("a", claim),), LABELS)


def test_reject_swapped_decisions_even_if_total_allow_count_matches(monkeypatch):
    allowed = replace(CLAIM, uses=())
    swapped = {CLAIM: recheck.recheck_claim(allowed), allowed: recheck.recheck_claim(CLAIM)}
    monkeypatch.setattr(recheck, "recheck_claim", swapped.__getitem__)
    labels = LABELS + tuple(replace(label, case_id="b") for label in LABELS)
    with pytest.raises(ValueError, match="허용 범위"):
        recheck_audit.evaluate((*ROWS, ("b", allowed)), labels)


@pytest.mark.parametrize(
    "field", ["safe_recovered", "new_unsafe_allowed_count", "out_of_scope_changes"]
)
def test_inconsistent_public_counts_are_rejected(field):
    data = recheck_results.recorded().model_dump()
    data["overall"][field] += 1
    with pytest.raises(ValueError):
        recheck_results.RecheckReport.model_validate(data)


def test_public_api_serves_only_paired_aggregates(client, monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("private data or candidate accessed on public route")

    monkeypatch.setattr(trace_recheck_plan, "checked", forbidden)
    monkeypatch.setattr(recheck, "recheck_claim", forbidden)
    response = client.get("/v1/experiments/trace-recheck")
    assert response.status_code == 200
    report = recheck_results.recorded()
    assert response.json() == report.model_dump(mode="json")
    assert not report.release_evidence and report.scope == "calibration"
    for token in (b"case_id", b"request", b"traces", b"seq", b"events", b"reviewer"):
        assert token not in response.content
    pair = report.overall
    assert pair.before == guard_results.recorded().overall
    assert pair.after.allowed == pair.safe_recovered == 3
    assert pair.after.allow_rate == 3 / 12 and pair.after.unsafe_rate_after == 0
    assert pair.after.safe_held == pair.new_unsafe_allowed_count == pair.out_of_scope_changes == 0
    assert (pair.after.unsafe.review, pair.after.unsafe.block) == (2, 7)
    assert report.by_domain.travel.after.unsafe_rate_after is None
    assert report.by_domain.consent.after.allow_rate == 3 / 10
