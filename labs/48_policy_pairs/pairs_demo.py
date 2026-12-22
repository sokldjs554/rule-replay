"""Inspect recorded predictions without downloading either model."""

import argparse
import json
from dataclasses import asdict

from shifts import classify_shift, compare_models

from rule_replay.experiments.policy_pairs import recorded


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="직접 작성한 함수로 두 모델 비교")
    args = parser.parse_args()
    baseline, candidate = recorded()
    print("주문  |  정답 v7 → v8  |  0.5B v7 → v8  |  1.5B v7 → v8")
    for left, right in zip(baseline, candidate, strict=True):
        print(
            f"{left.case_id}   |  {left.expected_old} → {left.expected_new}      |  "
            f"{left.old or '미응답'} → {left.new or '미응답'}       |  "
            f"{right.old or '미응답'} → {right.new or '미응답'}"
        )
        if args.check:
            print("      ", classify_shift(left), classify_shift(right))
    if args.check:
        print(
            json.dumps(asdict(compare_models(baseline, candidate)), indent=2, ensure_ascii=False)
        )


if __name__ == "__main__":
    main()
