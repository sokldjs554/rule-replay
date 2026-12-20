"""합성 공급사를 실행한다. --score를 붙이면 직접 작성한 두 함수를 연결한다."""

import argparse

from travel_review import classify_trip, fold_notices

from rule_replay.compare.travel import report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--score", action="store_true")
    args = parser.parse_args()
    result = report()
    print(f"{result.goal.family} · {result.goal.change}")
    for run in result.runs:
        rows = run.notices()
        print(
            f"{run.mode} · {run.title} · 알림 {[n.event_id for n in rows]} · 원장 {run.observed.effects}"
        )
        if args.score:
            receipts = fold_notices(rows)
            print(" ", receipts, classify_trip(run.diff, receipts))


if __name__ == "__main__":
    main()
