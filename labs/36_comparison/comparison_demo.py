"""Public synthetic rows only. No model, weights or private files needed."""

import argparse
from dataclasses import replace

from comparison import compare_runs, pair_cases

from rule_replay.holdout.score_demo import ROWS

BASELINE = ROWS
EDITS = {
    ("C1", "erasure"): "unknown",
    ("C1", "uses"): (2, 4),
    ("T1", "trip"): None,
    ("T2", "trip"): "resolved",
    ("T3", "trip"): "resolved",
}
CANDIDATE = tuple(
    replace(r, actual=EDITS.get((r.case_id, r.field), r.actual)) for r in reversed(ROWS)
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compare", action="store_true")
    args = parser.parse_args()
    print("가상 사례 5건 · 실제 모델 출력과 분리한 연습용 입력")
    for name, rows in (("기존", BASELINE), ("후보", CANDIDATE)):
        print(name)
        for row in rows:
            print(row)
    if args.compare:
        for pair in pair_cases(BASELINE, CANDIDATE):
            print(pair)
        print(compare_runs(BASELINE, CANDIDATE))


if __name__ == "__main__":
    main()
