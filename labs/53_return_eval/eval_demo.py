"""Small invented examples. No access to any private artifact or model."""

import argparse

from return_eval import evaluate_round, score_slice

from rule_replay.experiments.return_inputs import Row

ROWS = (
    Row("D1", "v7", "general_8_14", "거절", "승인", "거절"),
    Row("D1", "v8", "general_8_14", "승인", "승인", "승인"),
    Row("D2", "v7", "transition", "거절", "거절", "거절"),
    Row("D2", "v8", "transition", "검토", "승인", "검토"),
    Row("D3", "v7", "fresh_after_48h", "거절", "거절", "거절"),
    Row("D3", "v8", "fresh_after_48h", "거절", None, None),
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    print("공개 연습 · 가상 주문 3건 · 두 판본 각 3행")
    for row in ROWS:
        print(row)
    if args.check:
        print(score_slice(tuple(r for r in ROWS if r.version == "v8")))
        print(evaluate_round(ROWS))


if __name__ == "__main__":
    main()
