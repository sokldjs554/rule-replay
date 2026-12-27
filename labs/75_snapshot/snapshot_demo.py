"""Inspect captured store reads or check the submitted read-only audit."""

import argparse
from contextlib import nullcontext

from rule_replay.experiments import handoff_snapshot_trial as trial
from rule_replay.experiments.reconcile_pg import local_postgres


def show(batches, grade=False):
    if grade:
        from snapshot import audit_snapshot
    for batch in batches:
        print(batch.source.model, "기준 이관", len(batch.source.roster), "건")
        for name, cases in batch.groups.items():
            print(
                name,
                "대조 대상",
                len(cases),
                "이관 조회",
                sum(len(c.heads) for c in cases),
                "원장 조회",
                sum(len(c.proofs) for c in cases),
                "최종 종결 표시",
                sum(c.heads[-1].closed_at is not None for c in cases),
            )
            if grade:
                summary, decision = trial.check(batch, name, audit_snapshot)
                print("  판정", summary, "합성 심사", decision.status)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="제출 함수 검사")
    parser.add_argument(
        "--layout",
        choices=("sqlite", "postgres", "sqlite-pg", "pg-sqlite"),
        default="sqlite",
        help="이관 저장소와 주문 원장 순서",
    )
    args = parser.parse_args()
    with local_postgres() if args.layout != "sqlite" else nullcontext() as pg:
        batches = trial.replay(args.layout, pg)
    show(batches, args.check)


if __name__ == "__main__":
    main()
