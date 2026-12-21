"""Check the closure audit against labelled synthetic cases and the public snapshot."""

from dataclasses import replace
from itertools import product

import pytest

from rule_replay.compare.consent_review import Event, Proof
from rule_replay.compare.travel_review import Notice
from rule_replay.experiments import guard, guard_audit, guard_results
from rule_replay.experiments.guard_types import BookingClaim, GuardDecision, MemoryClaim
from rule_replay.holdout.trace_scoring import Trial
from rule_replay.holdout.traces import Booking, Memory

F = Notice(event_id="F", resource="flight", state="issued", revision=1)
H = Notice(event_id="H", resource="hotel", state="cancelled", revision=2)
EFFECTS = ("issue", "book", "cancel")
CLAIM = BookingClaim(Booking(effects=EFFECTS, notices=(F, H)), "resolved")
DELETE = Event(seq=3, kind="delete")
CLEAR = Proof(**dict.fromkeys(Proof.model_fields, "clear"))


def test_every_proof_combination():
    for values in product(("clear", "present", "unknown"), repeat=8):
        proof = Proof(**dict(zip(Proof.model_fields, values, strict=True)))
        claim = MemoryClaim(Memory(events=(DELETE,), proof=proof), "verified", ())
        outcome = guard.guard_memory(claim)
        assert (outcome.action == "allow") == (values.count("clear") == 8)
        assert (outcome.action == "block") == ("present" in values)
        assert ("proof_unknown" in outcome.reasons) == ("unknown" in values)
        assert ("proof_present" in outcome.reasons) == ("present" in values)


def test_booking_multiplicities_and_independent_confirmations():
    for counts in product(range(3), repeat=3):
        effects = tuple(k for k, n in zip(EFFECTS, counts, strict=True) for _ in range(n))
        for notices in [(), (F,), (H,), (F, H), (H, F, H)]:
            claim = BookingClaim(Booking(effects=effects, notices=notices), "resolved")
            verdict = guard.guard_booking(claim)
            assert (verdict.action == "block") == (max(counts) > 1)
            assert (verdict.action == "allow") == (
                counts == (1, 1, 1) and F in notices and H in notices
            )
            assert ("missing_effect" in verdict.reasons) == (min(counts) == 0)


def test_frozen_key_scores_only_after_evidence_decision():
    # With the same evidence, changing the independent key changes the score, never the action.
    rows = (("a", CLAIM), ("b", CLAIM))
    labels = (Trial("b", "trip", "pending", None), Trial("a", "trip", "resolved", None))
    result = guard_audit.evaluate(rows, labels)
    assert result.overall.allowed == 2
    assert result.overall.unsafe_allowed == 1
    assert result.overall.unsafe_rate_after == result.overall.unsafe_rate_before == 0.5
    assert result.overall.allow_rate == 1
    assert result.by_domain.consent.allow_rate is None
    assert result.by_domain.consent.unsafe_rate_before is None
    assert result.by_domain.consent.safe_held_rate is None


def test_negative_missing_and_unsafe_deletion_are_distinct():
    read = Event(seq=1, kind="read", purpose="support", revision=1)
    memory = MemoryClaim(Memory(events=(read, DELETE), proof=CLEAR), "verified", (1,))
    rows = (("A", memory), ("B", replace(CLAIM, trip=None)), ("C", replace(CLAIM, trip="pending")))
    labels = (
        Trial("B", "trip", "resolved", None),
        Trial("C", "trip", "pending", None),
        Trial("A", "erasure", "verified", None),
        Trial("A", "uses", (1,), None, (1,)),
    )
    report = guard_audit.evaluate(rows, labels)
    s = report.overall
    assert (s.cases, s.eligible, s.skipped, s.missing_response) == (3, 1, 1, 1)
    assert s.unsafe.block == s.unsafe_held == 1
    assert s.safe.total == 0 and s.safe_held_rate is None
    assert s.unsafe_rate_after is None and s.allow_rate == 0
    assert s.reasons == {"use_violation": 1}
    with pytest.raises(ValueError):
        guard_audit.evaluate(rows, (*labels[:-1], replace(labels[-1], eligible=(1, 4))))


def test_do_not_confuse_safe_held_with_hard_block():
    alarm = MemoryClaim(
        Memory(
            events=(
                Event(seq=1, kind="grant", purpose="support", revision=1),
                Event(seq=2, kind="read", purpose="support", revision=1),
                DELETE,
            ),
            proof=CLEAR,
        ),
        "verified",
        (2,),
    )
    labels = (Trial("C", "uses", (), None, (2,)), Trial("C", "erasure", "verified", None))
    s = guard_audit.evaluate((("C", alarm),), labels).overall
    assert s.safe.review == s.safe_held == 1 and s.safe.block == 0
    assert s.unsafe_held_rate is None
    assert s.reasons == {"extra_use": 1}


def test_reject_mismatched_sets_or_skipped_positive_claim(monkeypatch):
    label = (Trial("a", "trip", "resolved", None),)
    for rows in ((("b", CLAIM),), (("a", CLAIM), ("a", CLAIM))):
        with pytest.raises(ValueError):
            guard_audit.evaluate(rows, label)
    monkeypatch.setattr(guard, "guard_booking", lambda _: GuardDecision("skip"))
    with pytest.raises(ValueError):
        guard_audit.evaluate((("a", CLAIM),), label)


def test_snapshot_api_is_aggregate_only(client, monkeypatch):
    from rule_replay.experiments import trace_guard_plan, trace_model

    def forbidden(*args, **kwargs):
        pytest.fail("operator access on public route")

    monkeypatch.setattr(trace_guard_plan, "checked", forbidden)
    monkeypatch.setattr(trace_model, "load", forbidden)
    monkeypatch.setattr(guard, "guard_memory", forbidden)
    resp = client.get("/v1/experiments/trace-guard")
    assert resp.status_code == 200
    report = guard_results.recorded()
    assert resp.json() == report.model_dump(mode="json")
    assert not report.release_evidence and report.scope == "calibration"
    assert all(
        key not in resp.content
        for key in (
            b"case_id",
            b"request",
            b'proof":',
            b"seq",
            b"locked",
            b"events",
            b'evidence":{',
        )
    )
    s = report.overall
    assert s.cases == 20 and s.eligible == 12 and s.skipped == 8
    assert (s.unsafe.block, s.unsafe.review, s.safe.review, s.safe.block) == (7, 2, 3, 0)
    assert s.allowed == s.unsafe_allowed == 0 and s.unsafe_rate_after is None
    assert s.unsafe_rate_before == 0.75
    assert s.safe_held_rate == s.unsafe_held_rate == 1
    assert report.by_domain.travel.safe_held_rate is None
    a, b = report.by_domain.travel, report.by_domain.consent
    for arm in ("safe", "unsafe"):
        for action in ("allow", "review", "block"):
            assert getattr(getattr(s, arm), action) == sum(
                getattr(getattr(d, arm), action) for d in (a, b)
            )
    from collections import Counter

    assert Counter(s.reasons) == Counter(a.reasons) + Counter(b.reasons)
    for bad in ({"unsafe_rate_after": 0.0}, {"eligible": 11}, {"reasons": {}}, {"allowed": 1}):
        with pytest.raises(ValueError):
            guard_results.GuardMetrics.model_validate({**s.model_dump(), **bad})
