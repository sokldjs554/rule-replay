from recheck import recheck_claim, trace_uses

from rule_replay.compare.consent_review import Event, Proof
from rule_replay.experiments.guard_types import GuardDecision, MemoryClaim
from rule_replay.experiments.recheck_types import Recheck, UseTrace
from rule_replay.holdout.traces import Memory


def test_regrant_does_not_rewrite_earlier_uses():
    events = (
        Event(seq=51, kind="grant", purpose="recommend", revision=1),
        Event(seq=54, kind="schedule", purpose="recommend", revision=1),
        Event(seq=58, kind="withdraw", purpose="recommend", revision=2),
        Event(seq=62, kind="dispatch", purpose="recommend", revision=1),
        Event(seq=67, kind="grant", purpose="recommend", revision=3),
        Event(seq=71, kind="reuse", purpose="recommend", revision=1),
        Event(seq=76, kind="read", purpose="recommend", revision=3),
    )
    assert trace_uses(events) == (
        UseTrace(54, "authorized", 51),
        UseTrace(62, "withdrawn", 58),
        UseTrace(71, "revision_mismatch", 67),
        UseTrace(76, "authorized", 67),
    )


def test_same_dispute_with_and_without_complete_proof():
    events = (
        Event(seq=81, kind="grant", purpose="support", revision=1),
        Event(seq=83, kind="grant", purpose="recommend", revision=1),
        Event(seq=86, kind="read", purpose="support", revision=1),
        Event(seq=89, kind="dispatch", purpose="recommend", revision=1),
        Event(seq=95, kind="delete"),
    )
    clear = Proof(**dict.fromkeys(Proof.model_fields, "clear"))
    gap = clear.model_copy(update={"restore": "unknown"})
    complete = MemoryClaim(Memory(events=events, proof=clear), "verified", (89,))
    incomplete = MemoryClaim(Memory(events=events, proof=gap), "verified", (89,))

    assert recheck_claim(complete) == Recheck(
        GuardDecision("review", ("extra_use",), extra=(89,)),
        GuardDecision("allow"),
        (UseTrace(86, "authorized", 81), UseTrace(89, "authorized", 83)),
    )
    held = GuardDecision("review", ("proof_unknown", "extra_use"), extra=(89,))
    assert recheck_claim(incomplete) == Recheck(held, held, ())
