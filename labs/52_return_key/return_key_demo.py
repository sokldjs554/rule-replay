"""Public examples only. No access to reviewer sheets or model outputs."""

import argparse

from return_consensus import audit_votes, finalize_key

from rule_replay.holdout.return_key import Ruling, Vote

ROWS = (
    Vote("P3", "v8", "검토", "검토"),
    Vote("P1", "v7", "승인", "승인"),
    Vote("P2", "v7", "거절", "승인"),
    Vote("P3", "v7", None, "거절"),
    Vote("P1", "v8", "승인", "승인"),
    Vote("P2", "v8", "승인", "승인"),
)
RULINGS = (
    Ruling("P3", "v7", "거절", "구매일과 신청일 사이 12일"),
    Ruling("P2", "v7", "거절", "구매일과 신청일 사이 9일"),
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    print("가상 연습 주문 3건 · 판정 쌍 6개")
    for row in ROWS:
        print(row)
    if args.check:
        print(audit_votes(ROWS))
        print(finalize_key(ROWS, RULINGS))


if __name__ == "__main__":
    main()
