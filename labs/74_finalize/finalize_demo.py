"""Inspect synthetic store changes or check the submitted functions."""

import argparse
from contextlib import nullcontext

from rule_replay.experiments.handoff_finalize_trial import replay
from rule_replay.experiments.reconcile_pg import local_postgres


def show(runs):
    for run in runs:
        print(run.model, "기준 이관", run.cases, "건")
        for group in run.groups:
            print(
                group.condition,
                "조건부 요청",
                len(group.traces),
                "작업자 저장",
                sum(t.worker_writes for t in group.traces),
                "다른 작업자 저장",
                sum(t.peer_writes for t in group.traces),
                "응답 유실",
                sum(t.direct is None for t in group.traces),
                "종결 표시",
                sum(t.observed.closed_at is not None for t in group.traces),
            )
            if group.summary is not None:
                print("  판정", group.summary, "합성 심사", group.decision.status)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="제출 함수로 직접 실행")
    parser.add_argument("--postgres", action="store_true", help="일회용 PostgreSQL 17 사용")
    args = parser.parse_args()
    finalize_once = None
    if args.check:
        from finalize import finalize_once
    with local_postgres() if args.postgres else nullcontext() as pg:
        show(replay(pg, finalize_once))


if __name__ == "__main__":
    main()
