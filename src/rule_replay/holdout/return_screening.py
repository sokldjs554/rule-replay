"""Replay the committed return screening round. Never print per-order data."""

import argparse
import json
from dataclasses import asdict
from math import comb
from pathlib import Path

from rule_replay import store
from rule_replay.holdout import return_pool as pool
from rule_replay.holdout.return_split import screen_pool
from rule_replay.policy.document import digest

RECORD = "return-screening-v1"


def summarize(rows: tuple[pool.Sample, ...]) -> dict:
    result = screen_pool(rows, pool.THRESHOLD)
    new = sum(r.side == "candidate" for r in rows)
    past = len(rows) - new
    return {
        "history": past,
        "candidates": new,
        "history_candidate_pairs": past * new,
        "candidate_pairs": comb(new, 2),
        "threshold_percent": pool.THRESHOLD,
        "blocked": len(result.blocked),
        "review": len(result.review),
        "clear": len(result.clear),
        "groups": len(result.groups),
        "links": len(result.links),
        "status": result.status,
        "screening_digest": digest(asdict(result)),
    }


def private_record(folder: Path) -> dict:
    return {
        "protocol": pool.commitment(),
        "screening": summarize(pool.private_batch(folder)),
        "release_evidence": False,
    }


def verify_round(folder: Path) -> dict:
    record = private_record(folder)
    if digest(record) != digest(json.loads(store.data_file(RECORD))):
        raise ValueError("재실행 결과가 고정한 분리 기록과 다릅니다.")
    return record


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, help="고정한 원본 두 파일이 있는 비공개 폴더")
    args = parser.parse_args()
    try:
        record = verify_round(args.folder)
    except (OSError, ValueError):
        parser.exit(2, "입력 또는 분리 결과 검증에 실패했습니다. 회차 기록을 확인하세요.\n")
    print(json.dumps(record, indent=2))
    if record["screening"]["status"] != "eligible":
        parser.exit(1, "중복 또는 검토 대상이 남아 있습니다.\n")


if __name__ == "__main__":
    main()
