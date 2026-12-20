"""공개 예시로 연습한다. 비공개 초안을 지정하면 원문과 ID를 출력하지 않는다."""

import argparse
from pathlib import Path

from trace_overlap import review_pairs

from rule_replay.holdout import trace_pool, traces


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--score", action="store_true")
    parser.add_argument("--threshold", type=int, default=90)
    parser.add_argument("--draft", type=Path)
    args = parser.parse_args()
    if not 1 <= args.threshold <= 100:
        parser.error("임계값은 1부터 100까지의 정수여야 합니다.")
    if args.draft:
        try:
            draft = trace_pool.check(args.draft)
        except ValueError as exc:
            parser.error(str(exc))
        rows = traces.development(traces.references()) + tuple(r.trace() for r in draft.candidates)
        print("비공개 합성 후보", len(draft.candidates), "· 공개 기준 포함", len(rows))
    else:
        demo = traces.demo(args.threshold)
        rows = demo.traces
        for t in rows:
            print(t.id, t.split, "→", *t.tokens)
    print("정확 일치 또는 같은 가족으로 연결된 분할 간 그룹", len(traces.exact(rows)))
    if args.score:
        pairs = review_pairs(rows, args.threshold) if args.draft else demo.pairs
        print("검토할 쌍", len(pairs), "· 기준", args.threshold, "%")
        if not args.draft:
            for pair in pairs:
                print(pair.left, pair.right, pair.common, pair.total)
    print("검토 대상 선정용 · 독립성 판정 및 배포 승인에서 제외")


if __name__ == "__main__":
    main()
