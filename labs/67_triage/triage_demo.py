"""Replay the fixture or check the two-stage submission with --check."""

import argparse
from collections import Counter
from contextlib import nullcontext

from rule_replay.experiments import triage_trial as trial
from rule_replay.experiments.reconcile_pg import local_postgres
from rule_replay.experiments.reconcile_trial import Script


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--replay", action="store_true", help="실습 66의 두 입력 묶음 재생")
    parser.add_argument("--postgres", action="store_true", help="일회용 Docker PostgreSQL 17 사용")
    parser.add_argument("--check", action="store_true", help="작성한 recover_once 실행")
    args = parser.parse_args()
    resolver = None
    if args.check:
        from triage import recover_once

        resolver = recover_once
    failures = 0
    with local_postgres() if args.postgres else nullcontext(Script()) as db:
        print(type(db).__name__, "제출 함수 검증" if resolver else "환경 검사 · 제출 함수 미실행")
        for label in ("0.5B", "1.5B") if args.replay else ("예제",):
            batch = trial.requests(label) if args.replay else (trial.example().intent,)
            rows = trial.run(batch, db, resolver)
            base = [r for r in rows if r.condition == "base"]
            print(label, "잔여 사유", dict(Counter(r.prior_reason for r in base)))
            for name, part in (
                ("기본", base),
                ("대조", [r for r in rows if r.condition != "base"]),
            ):
                print(
                    name,
                    len(part),
                    "조건부 접수",
                    sum("claim" in r.calls for r in part),
                    "조회",
                    sum("read" in r.calls for r in part),
                    "변경",
                    sum(r.writes for r in part),
                )
                if resolver:
                    print("판정", dict(Counter(r.result.action for r in part)))
            errors = Counter((r.scenario, r.condition, r.errors) for r in rows if r.errors)
            for error, n in errors.items():
                print(error, n)
            failures += errors.total()
    if failures:
        raise SystemExit(f"{failures}건 불일치")


if __name__ == "__main__":
    main()
