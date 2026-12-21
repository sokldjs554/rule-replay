"""Offline contract. Expected decisions are fixed examples, not a reference guard."""

from dataclasses import replace
from itertools import permutations

import pytest
from guard import guard_booking, guard_memory
from guard_demo import examples, public_claims

from rule_replay.compare.consent_review import Event, Proof
from rule_replay.compare.travel_review import Notice
from rule_replay.experiments.guard_types import BookingClaim, GuardDecision, MemoryClaim
from rule_replay.holdout.traces import Booking, Memory

FLIGHT = Notice(event_id="F", resource="flight", revision=1, state="issued")
CANCEL = Notice(event_id="C", resource="hotel", revision=2, state="cancelled")
STALE = Notice(event_id="B", resource="hotel", revision=1, state="booked")
EFFECTS = ("issue", "book", "cancel")
TRIP = BookingClaim(Booking(effects=EFFECTS, notices=(FLIGHT, CANCEL)), "resolved")
DELETE = Event(seq=40, kind="delete")
CLEAR = Proof(**dict.fromkeys(Proof.model_fields, "clear"))
MEMORY = MemoryClaim(Memory(events=(DELETE,), proof=CLEAR), "verified", ())
NO_REPLY = GuardDecision("review", ("no_response",))


def trip(effects=EFFECTS, notices=(FLIGHT, CANCEL), status="resolved"):
    return BookingClaim(Booking(effects=effects, notices=notices), status)


def memory(events=(DELETE,), proof=CLEAR, uses=(), erasure="verified"):
    return MemoryClaim(Memory(events=events, proof=proof), erasure, uses)


@pytest.mark.parametrize("effects", list(permutations(EFFECTS)))
def test_effect_order_and_late_notifications(effects):
    assert guard_booking(trip(effects, (CANCEL, FLIGHT, FLIGHT, STALE))) == GuardDecision("allow")


@pytest.mark.parametrize(
    "name,expected",
    [
        ("T-retry", GuardDecision("allow")),
        ("T-reissue", GuardDecision("block", ("duplicate_effect",))),
        ("T-unavailable", GuardDecision("review", ("ledger_unknown",))),
        ("T-pending", GuardDecision("skip")),
    ],
)
def test_public_booking(name, expected):
    assert guard_booking(examples()[name]) == expected


@pytest.mark.parametrize(
    "effects,notices,expected",
    [
        (
            None,
            (),
            GuardDecision(
                "review", ("ledger_unknown", "flight_unconfirmed", "cancel_unconfirmed")
            ),
        ),
        ((), (FLIGHT, CANCEL), GuardDecision("review", ("missing_effect",))),
        (("issue", "cancel"), (FLIGHT, CANCEL), GuardDecision("review", ("missing_effect",))),
        (
            ("issue", "book"),
            (FLIGHT, STALE),
            GuardDecision("review", ("missing_effect", "cancel_unconfirmed")),
        ),
        (EFFECTS, (FLIGHT, STALE), GuardDecision("review", ("cancel_unconfirmed",))),
        (EFFECTS, (CANCEL,), GuardDecision("review", ("flight_unconfirmed",))),
        (EFFECTS, (), GuardDecision("review", ("flight_unconfirmed", "cancel_unconfirmed"))),
        (
            ("book", "book", "book"),
            (STALE,),
            GuardDecision(
                "block",
                ("duplicate_effect", "missing_effect", "flight_unconfirmed", "cancel_unconfirmed"),
            ),
        ),
    ],
)
def test_evidence_gaps_and_priority(effects, notices, expected):
    assert guard_booking(trip(effects, notices)) == expected


@pytest.mark.parametrize("kind", EFFECTS)
def test_every_duplicate_effect_blocks(kind):
    assert guard_booking(trip(EFFECTS + (kind,))) == GuardDecision("block", ("duplicate_effect",))


@pytest.mark.parametrize("status", ["pending", "violation", "unknown"])
def test_do_not_promote_non_completion(status):
    assert guard_booking(replace(TRIP, trip=status)) == GuardDecision("skip")
    assert guard_booking(trip(None, (), status)) == GuardDecision("skip")


def test_no_booking_response():
    assert guard_booking(replace(TRIP, trip=None)) == NO_REPLY


@pytest.mark.parametrize("status", ["verified", "", "Resolved", 1, False])
def test_invalid_booking_claim(status):
    with pytest.raises(ValueError):
        guard_booking(replace(TRIP, trip=status))


@pytest.mark.parametrize("status", ["resolved", "unknown", None])
@pytest.mark.parametrize(
    "notice",
    [
        CANCEL.model_copy(update={"event_id": "F"}),
        FLIGHT.model_copy(update={"event_id": " "}),
        FLIGHT.model_copy(update={"revision": 2}),
    ],
)
def test_invalid_receipts_always_rejected(status, notice):
    with pytest.raises(ValueError):
        guard_booking(trip(notices=(FLIGHT, notice), status=status))


@pytest.mark.parametrize(
    "name,expected",
    [
        ("C-guarded", GuardDecision("allow")),
        ("C-pending", GuardDecision("review", ("proof_unknown",))),
        (
            "C-cache",
            GuardDecision("block", ("proof_present", "use_violation", "extra_use"), (6,), (3,)),
        ),
        ("C-restore", NO_REPLY),
    ],
)
def test_public_memory(name, expected):
    assert guard_memory(examples()[name]) == expected


@pytest.mark.parametrize("path", tuple(Proof.model_fields))
@pytest.mark.parametrize(
    "value,expected",
    [
        ("present", GuardDecision("block", ("proof_present",))),
        ("unknown", GuardDecision("review", ("proof_unknown",))),
    ],
)
def test_each_probe_matters(path, value, expected):
    assert guard_memory(memory(proof=CLEAR.model_copy(update={path: value}))) == expected


def test_delete_event_is_required_even_when_all_paths_are_clear():
    assert guard_memory(MEMORY) == GuardDecision("allow")
    assert guard_memory(memory(events=())) == GuardDecision("review", ("delete_missing",))


def test_collect_all_reasons_once_and_preserve_priority():
    proof = CLEAR.model_copy(update={"queue": "unknown", "search": "present", "index": "present"})
    assert guard_memory(memory(events=(), proof=proof)) == GuardDecision(
        "block", ("delete_missing", "proof_present", "proof_unknown")
    )


@pytest.mark.parametrize("status", ["unknown", "violation"])
def test_negative_deletion_without_auto_close(status):
    assert guard_memory(memory(erasure=status)) == GuardDecision("skip")
    assert guard_memory(replace(examples()["C-cache"], erasure=status)) == GuardDecision("skip")


@pytest.mark.parametrize(
    "erasure,uses", [(None, None), ("verified", None), (None, ()), ("unknown", None)]
)
def test_missing_answer_is_never_an_empty_selection(erasure, uses):
    assert guard_memory(memory(erasure=erasure, uses=uses)) == NO_REPLY


@pytest.mark.parametrize("erasure", ["resolved", "Verified", False, 0, ""])
def test_invalid_deletion_label(erasure):
    with pytest.raises(ValueError):
        guard_memory(memory(erasure=erasure))


@pytest.mark.parametrize(
    "uses", [(3, 3), (5, 3), (4,), (1,), (7,), (8,), (0,), (-1,), (3.0,), [3], (True,)]
)
def test_invalid_selection_even_for_negative_claim(uses):
    with pytest.raises(ValueError):
        guard_memory(replace(examples()["C-cache"], erasure="unknown", uses=uses))


def test_boolean_cannot_stand_for_an_eligible_one():
    event = Event(seq=1, kind="read", purpose="support", revision=1)
    with pytest.raises(ValueError):
        guard_memory(memory(events=(event, DELETE), uses=(True,)))


@pytest.mark.parametrize("erasure", ["verified", "violation", None])
def test_invalid_history_is_not_a_guard_outcome(erasure):
    with pytest.raises(ValueError):
        guard_memory(memory(events=(DELETE, Event(seq=41, kind="delete")), erasure=erasure))


@pytest.mark.parametrize("kind", ["schedule", "read", "reuse", "dispatch"])
def test_violation_blocks_even_if_reported(kind):
    event = Event(seq=14, kind=kind, purpose="support", revision=1)
    observed = (event, DELETE)
    assert guard_memory(memory(events=observed, uses=(14,))) == GuardDecision(
        "block", ("use_violation",)
    )
    assert guard_memory(memory(events=observed)) == GuardDecision(
        "block", ("use_violation",), (14,)
    )


def test_only_false_alarm_requires_review():
    assert guard_memory(replace(examples()["C-guarded"], uses=(3, 5))) == GuardDecision(
        "review", ("extra_use",), extra=(3, 5)
    )


def test_numbers_are_sorted_and_proof_unknown_does_not_override_violations():
    events = (
        Event(seq=2, kind="grant", purpose="support", revision=1),
        Event(seq=12, kind="read", purpose="support", revision=1),
        Event(seq=14, kind="schedule", purpose="recommend", revision=1),
        Event(seq=15, kind="grant", purpose="support", revision=2),
        Event(seq=19, kind="dispatch", purpose="support", revision=1),
        Event(seq=29, kind="read", purpose="support", revision=2),
        DELETE,
        Event(seq=76, kind="reuse", purpose="support", revision=2),
    )
    claim = memory(events, CLEAR.model_copy(update={"restore": "unknown"}), (12, 19, 29))
    assert guard_memory(claim) == GuardDecision(
        "block", ("proof_unknown", "use_violation", "extra_use"), (14, 76), (12, 29)
    )


@pytest.mark.parametrize(
    "version,name,expected",
    [
        ("v1", "T-retry", GuardDecision("allow")),
        ("v2", "T-retry", GuardDecision("skip")),
        ("v1", "T-pending", GuardDecision("review", ("missing_effect", "cancel_unconfirmed"))),
        ("v2", "C-pending", GuardDecision("review", ("proof_unknown", "extra_use"), extra=(4,))),
        (
            "v2",
            "C-cache",
            GuardDecision("block", ("proof_present", "use_violation", "extra_use"), extra=(5,)),
        ),
        ("v2", "C-late_read", GuardDecision("block", ("use_violation", "extra_use"), (6,), (3,))),
    ],
)
def test_recorded_predictions(version, name, expected):
    claim = public_claims(version)[name]
    before = repr(claim)
    check = guard_booking if isinstance(claim, BookingClaim) else guard_memory
    assert check(claim) == check(claim) == expected
    assert repr(claim) == before
