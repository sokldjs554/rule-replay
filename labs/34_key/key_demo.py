"""실습용 가상 응답이다. 비공개 검토표나 모델 출력은 사용하지 않는다."""

import argparse

from answer_key import audit_labels, build_key

from rule_replay.holdout.key_demo import ROWS, RULINGS


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--resolve", action="store_true")
    args = parser.parse_args()
    print("공개 연습 · 가상 사례 3건 · 판정 항목 4개")
    for row in ROWS:
        print(row)
    if args.resolve:
        print("조정 대상")
        for issue in audit_labels(ROWS):
            print(issue)
        print("정답표")
        for cell in build_key(ROWS, RULINGS):
            print(cell)


if __name__ == "__main__":
    main()
