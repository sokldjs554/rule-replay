"""Inspect hypothetical inputs and compare submitted projections with lab 40."""

import argparse
import json
from dataclasses import asdict
from typing import get_args

from sample_sizing import minimum_n, plan_sample

from rule_replay.experiments.closure_bounds import assess
from rule_replay.experiments.closure_inputs import (
    COVERAGE_FLOOR,
    MAX_CASES,
    RISK_CAP,
    TAIL_ALPHA,
    calibration,
)
from rule_replay.experiments.sizing_types import Metric, examples


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    cases = examples()
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--case", choices=tuple(cases), help="새 평가의 가상 시나리오")
    modes.add_argument("--minimum", choices=get_args(Metric), help="첫 번째 함수만 실행")
    parser.add_argument("--adverse", type=int, help="해당 지표에서 가정한 불리한 사건 수")
    parser.add_argument("--check", action="store_true", help="표본 구성 및 실습 40의 판정 확인")
    args = parser.parse_args()
    if (args.minimum is None) != (args.adverse is None) or (args.minimum and args.check):
        parser.error("--minimum과 --adverse는 함께 사용하고 --check와 분리하세요.")
    if args.minimum:
        print(
            json.dumps(
                {
                    "metric": args.minimum,
                    "adverse": args.adverse,
                    "minimum": minimum_n(args.minimum, args.adverse),
                    "release_evidence": False,
                }
            )
        )
        return
    name = args.case or "clean"
    scenario = cases[name]
    output = {
        "case": name,
        "source": "synthetic",
        "scenario": asdict(scenario),
        "criteria": {
            "tail_alpha": TAIL_ALPHA,
            "risk_cap": RISK_CAP,
            "coverage_floor": COVERAGE_FLOOR,
            "max_cases": MAX_CASES,
        },
        "calibration_reference_only": asdict(calibration()["overall-after"]),
        "release_evidence": False,
    }
    if args.check:
        plan = plan_sample(scenario)
        output["plan"] = asdict(plan)
        output["total"] = plan.total
        output["lab40"] = asdict(assess(plan.projected)) if plan.projected is not None else None
    print(json.dumps(output, indent=2))


if __name__ == "__main__":
    main()
