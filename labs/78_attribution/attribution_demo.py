"""Preview isolated lost replies or check the submitted resolver."""

import argparse
from contextlib import nullcontext

from rule_replay.experiments import handoff_attribution_trial as trial
from rule_replay.experiments.reconcile_pg import local_postgres


def show(cases, grade=False):
    if grade:
        from attribution import resolve_once
    for case in cases:
        view = case.observed
        if view is None:
            print(case.condition, "조회 결과 없음")
        else:
            print(
                case.condition,
                view.source,
                "개정",
                view.current.revision,
                "비율",
                str(view.current.percent) + "%",
                "전환 기록",
                int(view.receipt is not None),
            )
        if grade:
            answer = trial.check(case, resolve_once)
            print(" ", answer.writer, answer.reason, "최초 작업자 저장", case.writes)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="구현한 조회 함수와 판정 검증")
    parser.add_argument("--postgres", action="store_true", help="일회용 PostgreSQL 17 사용")
    args = parser.parse_args()
    with local_postgres() if args.postgres else nullcontext() as pg:
        show(trial.scenarios(pg), args.check)


if __name__ == "__main__":
    main()
