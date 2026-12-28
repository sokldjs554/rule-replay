"""Preview isolated rollback evidence or verify the submitted policy and SQL side effects."""

import argparse
from contextlib import nullcontext

from rule_replay.experiments import handoff_containment_trial as trial
from rule_replay.experiments.reconcile_pg import local_postgres


def show(cases, grade=False, pg=None):
    if grade:
        from containment import recover_once
    for case in cases:
        view = case.review.view
        slots = [s.slot for s in case.review.samples]
        print(case.group, case.name, "조회", view.source if view else "없음", "구간", slots)
        if grade:
            result = trial.check(case, recover_once, pg)
            plan = result.attempt.plan
            print(
                " ",
                plan.action,
                plan.reason,
                plan.slot,
                result.attempt.outcome,
                "호출",
                result.calls,
                "복구 저장",
                result.writes,
                "최종 비율",
                result.final.percent,
                "승인 전체 해제",
                result.cleared,
            )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check", action="store_true", help="제출한 판단과 복구 요청, SQL 상태 검증"
    )
    parser.add_argument("--postgres", action="store_true", help="일회용 PostgreSQL 17 사용")
    args = parser.parse_args()
    with local_postgres() if args.postgres else nullcontext() as pg:
        show(trial.scenarios(pg), args.check, pg)


if __name__ == "__main__":
    main()
