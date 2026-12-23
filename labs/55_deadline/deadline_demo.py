"""Only synthetic observations. No private files, weights or network."""

import argparse

from deadline import audit_deadlines, measure_effect

from rule_replay.experiments.deadline_inputs import Observation
from rule_replay.experiments.policy_focus import WindowFacts

EARLY = WindowFacts(2, 7, "days", True, "confirmed")
LONG = WindowFacts(2, 14, "days", True, "confirmed")
PAST = WindowFacts(172801, 172800, "seconds", True, "confirmed")
ROWS = (
    Observation("DemoA", "v7", EARLY, "승인", "거절", "거절", "승인"),
    Observation("DemoA", "v8", LONG, "승인", "승인", "승인", "승인"),
    Observation("DemoB", "v7", PAST, "거절", "거절", "거절", "승인"),
    Observation("DemoB", "v8", PAST, "거절", "거절", "거절", "거절"),
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    for row in ROWS:
        print(row)
        if args.check:
            print(measure_effect(row))
    if args.check:
        print(audit_deadlines(ROWS))


if __name__ == "__main__":
    main()
