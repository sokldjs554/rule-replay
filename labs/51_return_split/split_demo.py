"""Run only the public practice controls. No votes, keys or model calls."""

import argparse
import json
from dataclasses import asdict

from return_split import screen_pool

from rule_replay.holdout.return_pool import THRESHOLD, commitment, practice


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check", action="store_true", help="직접 작성한 함수를 공개 연습 자료에 적용"
    )
    args = parser.parse_args()
    rows = practice()
    print("공개 연습 · 과거 질문 65건 + 예시 6건 · 비공개 평가와 분리")
    print(f"유사도 기준 {THRESHOLD}% · 평가 계획 지문 {commitment()}")
    for r in rows:
        if r.side == "candidate" or r.id == "R10":
            print(
                r.id,
                r.family,
                r.timeline[:10] if r.timeline else "시각 없음",
                r.question,
                sep=" | ",
            )
    if args.check:
        print(json.dumps(asdict(screen_pool(rows)), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
