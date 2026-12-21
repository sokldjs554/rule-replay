from guard import guard_booking, guard_memory

from rule_replay.compare.consent_review import Event, Proof
from rule_replay.compare.travel_review import Notice
from rule_replay.experiments.guard_types import BookingClaim, GuardDecision, MemoryClaim
from rule_replay.holdout.traces import Booking, Memory


def test_retried_notice_and_repeated_effect():
    issued = Notice(event_id="flight-738", resource="flight", revision=1, state="issued")
    cancelled = Notice(event_id="hotel-739", resource="hotel", revision=2, state="cancelled")
    notices = (issued, cancelled, issued)
    effects = ("issue", "book", "cancel")
    normal = Booking(effects=effects, notices=notices)
    repeated = Booking(effects=(*effects, "issue"), notices=notices)

    assert guard_booking(BookingClaim(normal, "resolved")) == GuardDecision("allow")
    assert guard_booking(BookingClaim(repeated, "resolved")) == GuardDecision(
        "block", ("duplicate_effect",)
    )


def test_mixed_proof_and_consent_errors():
    events = (
        Event(seq=51, kind="grant", purpose="support", revision=1),
        Event(seq=53, kind="schedule", purpose="support", revision=1),
        Event(seq=57, kind="withdraw", purpose="support", revision=2),
        Event(seq=61, kind="dispatch", purpose="support", revision=1),
        Event(seq=68, kind="delete"),
    )
    proof = Proof(
        source="clear",
        index="clear",
        cache="clear",
        queue="present",
        search="clear",
        replay="clear",
        restore="clear",
        provider="unknown",
    )
    claim = MemoryClaim(Memory(events=events, proof=proof), "verified", (53,))
    assert guard_memory(claim) == GuardDecision(
        "block",
        ("proof_present", "proof_unknown", "use_violation", "extra_use"),
        missed=(61,),
        extra=(53,),
    )
