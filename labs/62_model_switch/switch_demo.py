"""Synthetic examples by default. --replay uses fixed responses only."""

import argparse

from rule_replay.experiments.boundary_inputs import Attempt, Pair
from rule_replay.experiments.boundary_plan import LIMIT
from rule_replay.experiments.corroboration_inputs import Trace
from rule_replay.experiments.policy_focus import WindowFacts
from rule_replay.experiments.retry_policy import reconsider
from rule_replay.experiments.switch_inputs import Match, validate_matches
from rule_replay.policy.document import digest


def pair(margin=30, *, early="승인", late="거절", retry=None, final_in="승인", final_out="거절"):
    """Build a toy trace. Final values are explicit so failures can be tested."""

    def attempt(offset, original, reply, final):
        facts = WindowFacts(LIMIT + offset, LIMIT, "seconds", True, "confirmed")
        calls = []

        def ask():
            calls.append(reply)
            return reply

        shadow = reconsider(facts, original, ask)
        if reply is not None and not calls:
            raise ValueError("기한 안의 거절에만 재질의합니다.")
        trace = Trace(digest(["toy62", offset]), facts, original, bool(calls), reply, shadow)
        return Attempt(trace, final)

    return Pair(
        margin,
        "observed",
        attempt(-margin, early, retry, final_in),
        attempt(margin, late, None, final_out),
    )


def demo():
    return (
        Match(pair(30), pair(30, late="승인")),
        Match(pair(45, early="거절", retry="거절"), pair(45)),
        Match(pair(80), pair(80)),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--replay", action="store_true")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    if args.replay:
        from rule_replay.experiments.switch_trial import replay

        rows = replay()
        print("고정 모델 기록 · Qwen2.5 0.5B / 1.5B")
    else:
        rows = demo()
        print("가상 예제 · 기준 / 후보")
    validate_matches(rows)
    print("마감 전후 · 최초 응답 → 기존 판정 → 근거 대조 후")

    def path(step):
        return " → ".join(
            v or "누락" for v in (step.trace.original, step.trace.shadow, step.candidate)
        )

    for row in rows:
        a, b = row.reference, row.challenger
        print(f"{a.margin}초 전  {path(a.inside)} / {path(b.inside)}")
        print(f"{a.margin}초 후  {path(a.outside)} / {path(b.outside)}")
    if args.check:
        from model_switch import audit_switch, compare_stage

        for stage in ("raw", "shadow", "final"):
            print(stage, compare_stage(rows, stage))
        print(audit_switch(rows))


if __name__ == "__main__":
    main()
