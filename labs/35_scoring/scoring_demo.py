"""가상 사례만 사용한다. 정답이나 예측을 외부로 전송하지 않는다."""

import argparse

from scoring import compare_fields, score

from rule_replay.holdout.score_demo import ROWS


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--score", action="store_true")
    args = parser.parse_args()
    print("공개 연습 · 가상 5건 · 7항목")
    for row in ROWS:
        print(row)
    if args.score:
        for finding in compare_fields(ROWS):
            print(finding)
        print(score(ROWS))


if __name__ == "__main__":
    main()
