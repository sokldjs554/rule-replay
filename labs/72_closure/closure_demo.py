"""Preview observation counts or verify the integrated handoff replay."""

import argparse
from contextlib import nullcontext

from rule_replay.experiments import handoff_closure_trial as trial
from rule_replay.experiments.handoff_closure_report import measure
from rule_replay.experiments.reconcile_pg import local_postgres


def check(batch, condition, resolve, summarize):
    group = measure(batch, condition, resolve, summarize)
    return group.summary, group.decision


def run(batches, grade):
    if grade:
        from closure import resolve_history, summarize_closures
    for batch in batches:
        print(batch.model, "기준 이관", len(batch.roster), "건")
        for condition, rows in batch.groups.items():
            print(
                condition,
                "보고 수신",
                sum(len(r.history.updates) for r in rows),
                "추가 저장이 반영된 사건",
                sum(r.late_writes for r in rows),
                "시스템 완료 표시",
                sum(r.claimed for r in rows),
            )
            if grade:
                summary, decision = check(batch, condition, resolve_history, summarize_closures)
                print("  판정", summary, "합성 심사", decision.status)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="직접 구현한 함수 검사")
    parser.add_argument("--postgres", action="store_true", help="일회용 PostgreSQL 17 사용")
    args = parser.parse_args()
    with local_postgres() if args.postgres else nullcontext() as pg:
        batches = trial.replay(pg)
    run(batches, args.check)


if __name__ == "__main__":
    main()
