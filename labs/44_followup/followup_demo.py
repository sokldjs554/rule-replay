"""Inspect public rollout checkpoints and optional what-if readings offline."""

import argparse
import json
from dataclasses import asdict
from typing import get_args

from followup import classify_window, plan_followup

from rule_replay.experiments.followup_inputs import MAX_EXTRA, Tail, checkpoints, simulate
from rule_replay.experiments.rollout import report


def main():
    points = checkpoints()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=sorted(points))
    parser.add_argument("--tail", choices=get_args(Tail), default="none")
    parser.add_argument("--budget", type=int, choices=range(MAX_EXTRA + 1), default=1)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--signals", action="store_true", help="원본 여섯 구간 진단")
    mode.add_argument("--check", action="store_true", help="추가 관측 계획 실행")
    args = parser.parse_args()
    if not args.case and (args.tail != "none" or args.budget != 1 or args.signals or args.check):
        parser.error("가상 입력과 함수 실행에는 --case를 지정하세요.")
    original = report()
    output = {
        "source": original.capture.protocol,
        "digest": original.capture.digest,
        "release_evidence": False,
        "original_stats": asdict(original.stats),
    }
    if args.case:
        point = points[args.case]
        study = simulate(point, args.tail, args.budget)
        output.update(
            case=args.case,
            recorded=asdict(point),
            hypothetical={
                "tail": args.tail,
                "budget": args.budget,
                "extra": [asdict(r) for r in study.extra],
            },
        )
        if args.check:
            output["plan"] = asdict(plan_followup(study))
        if args.signals:
            output["signals"] = [classify_window(r) for r in study.history]
    else:
        output["incomplete"] = {
            key: asdict(point.history[-1])
            for key, point in points.items()
            if point.original_verdict == "incomplete"
        }
    print(json.dumps(output, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
