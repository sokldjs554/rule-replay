"""Inspect aggregate inputs, or run the student's bounds without any model calls."""

import argparse
import json
from dataclasses import asdict

from closure_bounds import assess, upper_limit

from rule_replay.experiments.closure_inputs import ClosureCounts, calibration

SYNTHETIC = {
    "one-error": ClosureCounts(3, 2, 1, 8),
    "none-allowed": ClosureCounts(0, 12, 0, 30),
    "threshold-low": ClosureCounts(407, 0, 0, 408),
    "threshold-high": ClosureCounts(408, 0, 0, 408),
}


def main():
    recorded = calibration()
    cases = {**recorded, **SYNTHETIC}
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=tuple(cases), default="overall-after")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--check", action="store_true", help="세 지표를 함께 평가")
    modes.add_argument("--limit", nargs=2, type=int, metavar=("K", "N"), help="단독 95%% 상한")
    args = parser.parse_args()
    if args.limit is not None:
        print(upper_limit(*args.limit))
        return
    counts = cases[args.case]
    output = {
        "case": args.case,
        "source": "calibration" if args.case in recorded else "synthetic",
        "counts": asdict(counts),
        "release_evidence": False,
    }
    if args.check:
        output["bounds"] = asdict(assess(counts))
    print(json.dumps(output, indent=2))


if __name__ == "__main__":
    main()
