"""Small fictional traces. No model, private prompts or review files needed."""

from rule_replay.experiments.policy_focus import WindowFacts
from rule_replay.experiments.residual_inputs import Trial
from rule_replay.experiments.retry_inputs import Scored
from rule_replay.experiments.retry_policy import reconsider


def example(
    order_id, version, days, original, expected, candidate, *, reply=None, uncertain=False
):
    facts = WindowFacts(
        days, 7 if version == "v7" else 14, "days", True, "uncertain" if uncertain else "confirmed"
    )
    calls = []

    def ask():
        calls.append(reply)
        return reply

    prior = reconsider(facts, original, ask)
    return Trial(
        Scored(order_id, version, facts, original, bool(calls), reply, prior, expected), candidate
    )


def demo():
    return (
        example("Mug", "v7", 2, "거절", "승인", "승인", reply="거절"),
        example("Mug", "v8", 2, "거절", "승인", "승인", reply="거절"),
        example("Tray", "v7", 10, "거절", "거절", "거절"),
        example("Tray", "v8", 10, "승인", "승인", "승인"),
    )


if __name__ == "__main__":
    import sys

    from rule_replay.experiments.residual_inputs import validate_trials

    rows = demo()
    validate_trials(rows)
    if "--check" in sys.argv:
        from residual import audit_candidate, diagnose

        print([diagnose(t.prior) for t in rows])
        print(audit_candidate(rows))
    else:
        for t in rows:
            print(t.prior.order_id, t.prior.version, t.prior.shadow, "→", t.candidate)
