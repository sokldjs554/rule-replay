"""Inspect SQL read schedules without loading student code until --check."""

import argparse
from contextlib import nullcontext

from rule_replay.experiments import handoff_cutoff_trial as trial
from rule_replay.experiments.reconcile_pg import local_postgres


def show(run, grade=False):
    if grade:
        from cutoff import audit_cutoff
    print(
        "기본 이관",
        sum(len(s.roster) for s in run.sources),
        "건 · 종결 근거 대조",
        len(run.guards),
        "건",
    )
    for name, schedule in run.schedules.items():
        print(
            name,
            "심사 시각",
            schedule.cutoff,
            "첫 조회 쌍",
            sum(r.first is not None for r in schedule.rows),
            "재조회 쌍",
            sum(r.last is not None for r in schedule.rows),
        )
        if grade:
            result, reviews = trial.check(run, name, audit_cutoff)
            print(
                "  공통 구간", (result.start, result.end) if result.start is not None else "없음"
            )
            for batch, (summary, decision) in zip(run.sources, reviews, strict=True):
                print(
                    " ",
                    batch.model,
                    "해결",
                    summary.resolved,
                    "대기",
                    summary.pending,
                    "근거 부족",
                    summary.unsupported,
                    "합성 심사",
                    decision.status,
                )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="제출 함수 검사")
    parser.add_argument(
        "--layout",
        choices=("sqlite", "postgres", "sqlite-pg", "pg-sqlite"),
        default="sqlite",
        help="이관표와 주문 원장 순서",
    )
    args = parser.parse_args()
    with local_postgres() if args.layout != "sqlite" else nullcontext() as pg:
        run = trial.replay(args.layout, pg)
    show(run, args.check)


if __name__ == "__main__":
    main()
