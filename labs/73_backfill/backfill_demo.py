"""Preview only the synthetic inputs, or grade the submitted repair against frozen reads."""

import argparse
from contextlib import nullcontext

from rule_replay.experiments import handoff_backfill_trial as trial
from rule_replay.experiments.reconcile_pg import local_postgres


def run(batches, grade=False):
    if grade:
        from backfill import restore_gap
    for batch in batches:
        print(batch.source.model, "기준 이관", len(batch.source.roster), "건")
        for name, cases in batch.groups.items():
            patches = [case.response for case in cases if case.response is not None]
            print(
                name,
                "누락 사례",
                len(patches),
                "보관소 응답에 포함된 보고",
                sum(len(p.updates) for p in patches),
                "원본 순번 변경",
                sum(
                    c.response is not None and c.response.through != c.sample.history.through
                    for c in cases
                ),
                "완료 표시",
                sum(c.sample.claimed for c in cases),
            )
            if grade:
                summary, decision, fetches, reads = trial.check(batch, name, restore_gap)
                print(
                    "  원본 조회",
                    fetches,
                    "원장 조회",
                    reads,
                    summary,
                    "합성 심사",
                    decision.status,
                )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="제출 함수 검증")
    parser.add_argument("--postgres", action="store_true", help="일회용 PostgreSQL 17 사용")
    args = parser.parse_args()
    with local_postgres() if args.postgres else nullcontext() as pg:
        batches = trial.replay(pg)
    run(batches, args.check)


if __name__ == "__main__":
    main()
