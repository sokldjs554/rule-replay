"""Check fixtures alone, or explicitly run a lab 68 submission."""

import argparse
from collections import Counter
from contextlib import nullcontext

from rule_replay.experiments.handoff_trial import run
from rule_replay.experiments.reconcile_pg import local_postgres
from rule_replay.experiments.reconcile_trial import Script


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--replay", action="store_true", help="두 입력 묶음 재생")
    parser.add_argument("--postgres", action="store_true", help="일회용 PostgreSQL 17 사용")
    parser.add_argument("--check", action="store_true", help="제출 함수 실행")
    args = parser.parse_args()
    submit = audit = None
    if args.check:
        from handoff import audit_resolution, submit_handoff

        submit, audit = submit_handoff, audit_resolution
    failures = 0
    with local_postgres() if args.postgres else nullcontext(Script()) as db:
        print(
            "PostgreSQL" if args.postgres else "SQLite",
            "제출 함수 검증" if args.check else "환경 검사 · 제출 함수 미실행",
        )
        for model in ("0.5B", "1.5B") if args.replay else ("0.5B",):
            replay = run(model, db, submit, audit)
            print(model, "전달", replay.puts, "저장된 이관표", replay.tickets)
            if args.check:
                print("전달 판정", dict(Counter(replay.deliveries)))
            for label, base in (("기본", True), ("대조", False)):
                rows = [r for r in replay.rows if (r.condition == "base") == base]
                print(label, len(rows), "원장 조회", sum(r.reads for r in rows))
                if args.check:
                    print("검증 결과", dict(Counter(r.result.status for r in rows)))
                errors = Counter((r.scenario, r.condition, r.errors) for r in rows if r.errors)
                failures += errors.total()
                for err, n in errors.items():
                    print(err, n)
    if failures:
        raise SystemExit(f"{failures}건 불일치")


if __name__ == "__main__":
    main()
