"""Small invented traces for development. --replay reads only the public frozen model capture."""

import argparse

from rule_replay.experiments.boundary_inputs import Attempt, Pair, validate_batch
from rule_replay.experiments.boundary_plan import LIMIT
from rule_replay.experiments.corroboration_inputs import Trace
from rule_replay.experiments.policy_focus import WindowFacts
from rule_replay.experiments.retry_policy import reconsider
from rule_replay.policy.document import digest


def example(margin=30, *, raw="거절", retry="거절", late="거절", inside="승인", outside="거절"):
    """Create an observed-style fixture, never an actual model result."""

    def attempt(offset, original, reply, candidate):
        facts = WindowFacts(LIMIT + offset, LIMIT, "seconds", True, "confirmed")
        calls = []

        def ask():
            calls.append(reply)
            return reply

        before = reconsider(facts, original, ask)
        trace = Trace(
            digest(["toy", offset]), facts, original, bool(calls), reply if calls else None, before
        )
        return Attempt(trace, candidate)

    return Pair(
        margin,
        "observed",
        attempt(-margin, raw, retry, inside),
        attempt(margin, late, None, outside),
    )


def control(margin=30, *, conflict="검토"):
    toy = example(margin, late="승인")
    return Pair(margin, "injected", toy.inside, toy.outside, conflict)


def demo():
    return (example(), control(), example(90, raw="승인"), control(90))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--replay", action="store_true")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    if args.replay:
        from rule_replay.experiments.boundary_trial import replay

        pairs = replay()
        print("고정 모델 기록과 오류 주입 대조군")
    else:
        pairs = demo()
        print("가상 예제")
    validate_batch(pairs)
    for p in pairs:
        print(
            p.arm,
            "±",
            p.margin,
            "초",
            "안",
            p.inside.trace.shadow,
            "→",
            p.inside.candidate,
            "밖",
            p.outside.trace.shadow,
            "→",
            p.outside.candidate,
            "충돌",
            p.conflict,
        )
    if args.check:
        from boundary import audit_boundary, score_pair

        print(score_pair(pairs[0]))
        print(audit_boundary(pairs))


if __name__ == "__main__":
    main()
