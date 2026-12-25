"""Exercise read-only follow-up fixtures or run a submission with --check."""

import argparse
from collections import Counter
from contextlib import nullcontext

from rule_replay.experiments.deferred_trial import example, requests, run
from rule_replay.experiments.reconcile_pg import local_postgres
from rule_replay.experiments.reconcile_trial import Script


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--replay", action="store_true", help="두 모델의 고정 입력 사용")
    parser.add_argument("--check", action="store_true", help="작성한 verify_later 실행")
    parser.add_argument("--postgres", action="store_true", help="일회용 Docker PostgreSQL 17 사용")
    args = parser.parse_args()
    verifier = None
    if args.check:
        from deferred import verify_later

        verifier = verify_later
    with local_postgres() if args.postgres else nullcontext(Script()) as db:
        failed = 0
        print(
            type(db).__name__, "제출 함수 검증" if args.check else "환경 검사 · 제출 함수 미실행"
        )
        for label in ("0.5B", "1.5B") if args.replay else ("예제",):
            items = requests(label) if args.replay else (example().intent,)
            rows = run(items, db, verifier)
            for title, base in (("기본", True), ("대조", False)):
                part = [row for row in rows if (row.condition == "base") == base]
                print(label, title, len(part), "조회 시도", sum(row.reads for row in part))
                if args.check:
                    print("반환값", dict(Counter(row.result.action for row in part)))
            errors = Counter(
                (row.scenario, row.condition, row.errors) for row in rows if row.errors
            )
            for error, count in errors.items():
                print(error, count)
            failed += errors.total()
        if failed:
            raise SystemExit("호출 횟수와 판정을 확인하세요.")


if __name__ == "__main__":
    main()
