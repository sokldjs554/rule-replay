"""Inspect assumptions or run the student's collection calculations."""

import argparse
import json
from dataclasses import asdict

from collection import collection_probability, plan_collection

from rule_replay.experiments.collection_types import studies


def main():
    cases = studies()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=tuple(cases), default="balanced")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--probability", action="store_true", help="예산에서 양 끝점 확률 계산")
    modes.add_argument("--check", action="store_true", help="최소 수집량과 목표 달성 여부 계산")
    args = parser.parse_args()
    study = cases[args.case]
    output = {
        "case": args.case,
        "source": "synthetic",
        "unit": "eligible_completion_claim",
        "study": asdict(study),
        "release_evidence": False,
    }
    if args.probability:
        output["probability_at_budget"] = {
            "low": collection_probability(study.budget, study.quota, study.low),
            "high": collection_probability(study.budget, study.quota, study.high),
        }
    elif args.check:
        output["plan"] = asdict(plan_collection(study))
    print(json.dumps(output, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
