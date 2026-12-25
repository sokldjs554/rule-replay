"""Inspect the expected schedule without the learner functions, or run them with --check."""

import argparse
from collections import Counter

from rule_replay.experiments.preflight_inputs import Route
from rule_replay.experiments.reservation_inputs import Intent, Observation, State
from rule_replay.experiments.reservation_trial import plan, run, scenarios
from rule_replay.policy.document import digest


def example() -> Intent:
    return Intent(digest(["toy-order"]), 7, digest(["toy-key"]), Route("승인", "verified"))


def sample() -> tuple[Observation, ...]:
    """Three hand-written observations. These are not results of a reservation call."""
    a = example()
    b = Intent(a.binding, 7, digest(["other-key"]), a.route)
    saved = State(8, a.key)
    return (
        Observation("open", a, "created", "created", State(7, None), saved, 1),
        Observation("rival", b, "review", "review", saved, saved, 0),
        Observation("repeat", a, "replayed", "replayed", saved, saved, 0),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--replay", action="store_true")
    args = parser.parse_args()
    if args.check:
        from reservation import audit_reservations, reserve
    if not args.replay:
        print("가상 입력", example())
        print("첫 시나리오의 기대 순서", [row.expected for row in sample()])
    failed = False
    for label in ("0.5B", "1.5B") if args.replay else ("예제",):
        schedule = plan(label) if args.replay else scenarios(example(), ())
        expected = Counter(step.expected for s in schedule for step in s.steps)
        print(label, "시나리오", len(schedule), "시도", expected.total(), "기대값", dict(expected))
        if args.check:
            rows = run(schedule, reserve)
            audit = audit_reservations(rows)
            print("실행 결과", audit)
            if (
                audit.decision != "consistent"
                or audit.release_evidence is not False
                or any(row.actual != row.expected for row in rows)
            ):
                failed = True
    if failed:
        raise SystemExit("실행 기록에서 불일치를 확인하세요.")


if __name__ == "__main__":
    main()
