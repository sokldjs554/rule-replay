"""Public examples and boundary tests for the student's two functions."""

import sys
from dataclasses import replace

import pytest
from recheck import recheck_claim, trace_uses
from recheck_demo import CLEAR, DISPUTED, HISTORY, examples

from rule_replay.compare.consent_review import Event, Proof
from rule_replay.experiments.guard import guard_booking, guard_memory
from rule_replay.experiments.guard_types import BookingClaim, GuardDecision
from rule_replay.experiments.recheck_types import Recheck, UseTrace
from rule_replay.holdout.traces import Booking, Memory, references

FIRST = UseTrace(17, "authorized", 13)
SECOND = UseTrace(23, "authorized", 10)
LAST = UseTrace(35, "authorized", 29)
FULL = (FIRST, SECOND, LAST)
DELETE = Event(seq=8, kind="delete")


def event(seq, kind, rev=1, purpose="support"):
    return Event(seq=seq, kind=kind, purpose=purpose, revision=rev)


@pytest.mark.parametrize("kind", ["read", "schedule", "reuse", "dispatch"])
@pytest.mark.parametrize(
    "prior,status,basis",
    [
        ((event(3, "grant", 1, "recommend"),), "no_grant", None),
        ((event(3, "grant"),), "authorized", 3),
        ((event(3, "grant"), event(7, "grant", 2)), "revision_mismatch", 7),
        ((event(3, "grant"), event(5, "withdraw", 2)), "withdrawn", 5),
        ((event(3, "grant"), DELETE), "deleted", 8),
        ((DELETE,), "deleted", 8),
    ],
)
def test_use_at_its_own_time(kind, prior, status, basis):
    assert trace_uses((*prior, event(12, kind))) == (UseTrace(12, status, basis),)


def test_scope_and_order():
    assert trace_uses(HISTORY) == FULL
    assert trace_uses(()) == ()
    assert trace_uses((event(1, "blocked"), DELETE)) == ()


def test_no_retroactive_permission_or_retraction():
    events = (
        event(1, "read"),
        event(2, "grant"),
        event(3, "reuse", 2),
        event(4, "grant", 2),
        event(5, "dispatch", 2),
        event(7, "withdraw", 3),
        DELETE,
        event(11, "schedule", 2, "recommend"),
    )
    assert trace_uses(events) == (
        UseTrace(1, "no_grant", None),
        UseTrace(3, "revision_mismatch", 2),
        UseTrace(5, "authorized", 4),
        UseTrace(11, "deleted", 8),
    )


@pytest.mark.parametrize(
    "events",
    [
        [DELETE],
        (None,),
        (DELETE, Event(seq=9, kind="delete")),
        (DELETE, event(9, "grant")),
        (event(2, "grant"), event(2, "read")),
        (event(2, "grant"), event(1, "blocked")),
        (event(1, "withdraw", 2), event(2, "grant")),
        (event(1, "grant"), event(2, "withdraw")),
    ],
)
def test_reject_invalid_history_even_without_uses(events):
    with pytest.raises(ValueError):
        trace_uses(events)


@pytest.mark.parametrize("reported", [(17,), (23,), (35,), (17, 35), (17, 23, 35)])
def test_preserve_original_and_include_unreported_uses(reported):
    claim = replace(DISPUTED, uses=reported)
    before = GuardDecision("review", ("extra_use",), extra=reported)
    assert recheck_claim(claim) == Recheck(before, GuardDecision("allow"), FULL)


@pytest.mark.parametrize("name", sorted(set(examples()) - {"disputed"}))
def test_other_decisions_stay_intact(name):
    claim = examples()[name]
    before = guard_booking(claim) if isinstance(claim, BookingClaim) else guard_memory(claim)
    assert recheck_claim(claim) == Recheck(before, before)


@pytest.mark.parametrize("field", Proof.model_fields)
@pytest.mark.parametrize("value", ["present", "unknown"])
def test_all_proof_paths_are_required(field, value):
    proof = CLEAR.model_copy(update={field: value})
    claim = replace(DISPUTED, evidence=Memory(events=HISTORY, proof=proof))
    before = guard_memory(claim)
    assert recheck_claim(claim) == Recheck(before, before)


def test_delete_required():
    claim = replace(DISPUTED, evidence=Memory(events=HISTORY[:-1], proof=CLEAR))
    before = guard_memory(claim)
    assert recheck_claim(claim) == Recheck(before, before)


@pytest.mark.parametrize("trip", [None, "resolved", "unknown", "pending", "violation"])
def test_all_booking_evidence_is_out_of_scope(trip):
    for data in references().values():
        if isinstance(data, Booking):
            claim = BookingClaim(data, trip)
            before = guard_booking(claim)
            assert recheck_claim(claim) == Recheck(before, before)


@pytest.mark.parametrize("uses", [(17, 17), (True,), (24,), (35, 17)])
def test_bad_response_is_an_input_error_even_for_skip(uses):
    with pytest.raises(ValueError):
        recheck_claim(replace(DISPUTED, erasure="unknown", uses=uses))


@pytest.mark.parametrize(
    "bad",
    [
        (),
        (FIRST, LAST),
        (FIRST, SECOND, SECOND, LAST),
        (SECOND, FIRST, LAST),
        (FIRST, SECOND, LAST, UseTrace(41, "authorized", 29)),
        (FIRST, replace(SECOND, status="withdrawn"), LAST),
        (FIRST, replace(SECOND, basis_seq=None), LAST),
        (replace(FIRST, basis_seq=10), SECOND, LAST),
        (replace(FIRST, basis_seq=29), SECOND, LAST),
        (FIRST, SECOND, replace(LAST, basis_seq=13)),
        (FIRST, SECOND, replace(LAST, basis_seq=20)),
        (FIRST, SECOND, replace(LAST, basis_seq=29.0)),
        (FIRST, replace(SECOND, seq=23.0), LAST),
    ],
)
def test_partial_or_inconsistent_trace_cannot_release(monkeypatch, bad):
    monkeypatch.setattr(sys.modules[recheck_claim.__module__], "trace_uses", lambda events: bad)
    before = guard_memory(DISPUTED)
    assert recheck_claim(DISPUTED) == Recheck(before, before)


def test_single_reuse_after_revision_change():
    events = (event(1, "grant"), event(4, "grant", 7), event(5, "reuse", 7), DELETE)
    claim = replace(DISPUTED, evidence=Memory(events=events, proof=CLEAR), uses=(5,))
    assert recheck_claim(claim) == Recheck(
        GuardDecision("review", ("extra_use",), extra=(5,)),
        GuardDecision("allow"),
        (UseTrace(5, "authorized", 4),),
    )
