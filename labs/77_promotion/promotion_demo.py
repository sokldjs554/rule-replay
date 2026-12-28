"""Preview the review cohorts or run the submitted promotion on disposable registers."""

import argparse
from contextlib import nullcontext

from rule_replay.experiments import handoff_promotion_trial as trial
from rule_replay.experiments.reconcile_pg import local_postgres


def show(cases, grade=False, pg=None):
    if grade:
        from promotion import promote_once
    for case in cases:
        e = case.review.evidence
        print(
            case.cohort,
            case.condition,
            "명단",
            len(e.roster),
            "종결 주장",
            len(e.guards),
            "심사 순번",
            e.cutoff,
            "승인 기록",
            int(case.review.request.approval is not None),
        )
        if grade:
            out = trial.check(case, promote_once, pg)
            print(
                " ",
                out.attempt.decision.status,
                out.attempt.outcome,
                "호출",
                out.calls,
                "작업자 저장",
                out.writes,
                "최종 비율",
                out.final.percent,
            )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="제출한 구현과 SQL 저장 결과 검증")
    parser.add_argument("--postgres", action="store_true", help="일회용 로컬 PostgreSQL 17 사용")
    args = parser.parse_args()
    with local_postgres() if args.postgres else nullcontext() as pg:
        show(trial.scenarios(pg), args.check, pg)


if __name__ == "__main__":
    main()
