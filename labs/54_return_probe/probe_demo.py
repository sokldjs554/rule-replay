"""Invented training rows only. No access to private captures or weights."""

import argparse

from question_probe import audit_probe, diagnose

from rule_replay.experiments.policy_focus import WindowFacts
from rule_replay.experiments.probe_inputs import Trial

EARLY = WindowFacts(2, 7, "days", True, "confirmed")
EXTENDED = WindowFacts(2, 14, "days", True, "confirmed")
UNKNOWN = WindowFacts(10, 14, "days", True, "uncertain")
LATE = WindowFacts(10, 7, "days", True, "confirmed")
ROWS = (
    Trial("DemoA", "v7", EARLY, "승인", "거절", "거절", "승인"),
    Trial("DemoA", "v8", EXTENDED, "승인", "승인", "승인", "승인"),
    Trial("DemoB", "v7", LATE, "거절", "승인", "승인", "거절"),
    Trial("DemoB", "v8", UNKNOWN, "검토", "승인", "거절", "승인"),
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    for row in ROWS:
        print(row)
        if args.check:
            print(diagnose(row))
    if args.check:
        print(audit_probe(ROWS))


if __name__ == "__main__":
    main()
