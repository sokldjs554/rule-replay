"""실습용 가상 응답이다. 비공개 검토표나 모델 출력은 사용하지 않는다."""

import argparse

from answer_key import audit_labels, build_key

from rule_replay.holdout.trace_key import Ruling, Votes

ROWS = (
    Votes("T2", "trip", "unknown", "unknown"),
    Votes("C1", "uses", (4,), (), (3, 4, 7)),
    Votes("T1", "trip", "pending", None),
    Votes("C1", "erasure", "verified", "verified"),
)
RULINGS = (
    Ruling("T1", "trip", "pending", "원장은 맞지만 취소 확인 알림이 없음"),
    Ruling("C1", "uses", (4,), "철회한 목적의 이전 버전으로 4번에서 조회함"),
)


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
