"""가상 사례만 사용한다. 정답이나 예측을 외부로 전송하지 않는다."""

import argparse

from scoring import compare_fields, score

from rule_replay.holdout.trace_scoring import Trial

ROWS = (
    Trial("T1", "trip", "pending", "resolved"),
    Trial("C1", "uses", (2, 4), (4, 7), (2, 4, 7)),
    Trial("T2", "trip", "unknown", "unknown"),
    Trial("C2", "erasure", "verified", "verified"),
    Trial("C1", "erasure", "unknown", "verified"),
    Trial("T3", "trip", "resolved", None),
    Trial("C2", "uses", (), (), (1, 3)),
)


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
