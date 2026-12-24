"""Public toy observations, independent of private reviewer data and model runs."""

import sys

from rule_replay.experiments.policy_focus import WindowFacts
from rule_replay.experiments.residual_inputs import Trial
from rule_replay.experiments.retest_inputs import validate_retest
from rule_replay.experiments.retry_inputs import Scored
from rule_replay.experiments.retry_policy import reconsider
from rule_replay.holdout.retry_pool import Profile


def window(days, version, applicability="confirmed"):
    return WindowFacts(days, 7 if version == "v7" else 14, "days", True, applicability)


def example(
    order,
    version,
    days,
    *,
    original="승인",
    reply=None,
    expected="승인",
    candidate="승인",
    applicability="confirmed",
):
    facts = window(days, version, applicability)
    calls = []

    def ask():
        calls.append(reply)
        return reply

    before = reconsider(facts, original, ask)
    return Trial(
        Scored(order, version, facts, original, bool(calls), reply, before, expected), candidate
    )


HISTORY = (Profile(window(2, "v7"), None), Profile(window(5, "v7"), window(5, "v8")))
ROWS = (
    example("A", "v7", 2),
    example("A", "v8", 2, original="거절", reply="거절"),
    example("B", "v7", 2),
    example("B", "v8", 2),
    example("C", "v7", 5),
    example("C", "v8", 5),
)
V8 = tuple(t for t in ROWS if t.prior.version == "v8")

if __name__ == "__main__":
    validate_retest(HISTORY, ROWS)
    for t in ROWS:
        print(
            t.prior.order_id,
            t.prior.version,
            t.prior.facts.elapsed,
            "일",
            t.prior.shadow,
            "→",
            t.candidate,
            "정답",
            t.prior.expected,
        )
    if "--check" in sys.argv:
        from retest import assess_retest, score_windows

        print(score_windows(V8))
        print(assess_retest(HISTORY, ROWS))
