"""Bind two independent submissions, their unresolved cells and the final key to round 60."""

import argparse
import json
from pathlib import Path

from rule_replay.holdout import (
    key_resolution,
    retest_pool,
    retry_review,
    return_key,
    return_resolution,
)
from rule_replay.policy.document import digest


def assessment(batch: return_key.Batch, review: Path) -> return_resolution.Assessment:
    if batch.protocol != return_key.RETEST_PROTOCOL:
        raise ValueError("실습 60의 양식이 필요합니다.")
    return return_resolution.assess(
        batch, review / "retest-key-a.json", review / "retest-key-b.json"
    )


def resolve(batch: return_key.Batch, root: Path, *, freeze: bool = False) -> dict:
    review = root / "review"
    result = assessment(batch, review)
    rulings = review / "retest-rulings-complete.json"
    key = return_resolution.final_record(result, rulings if result.index else None)
    manifest = {
        "round": batch.source,
        "protocol": batch.protocol,
        "source": key["source"],
        "key": digest(key),
        "release_evidence": False,
    }
    for path, data in ((review / "retest-key-final.json", key), (root / "freeze.json", manifest)):
        if freeze:
            key_resolution._save(path, data)
        if path.is_symlink() or path.read_bytes() != key_resolution._encoded(data):
            raise ValueError("조정 내역 또는 확정 정답표가 다릅니다.")
    return key


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["audit", "freeze", "verify"])
    for name in ("folder", "previous", "candidates", "root"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    try:
        if (
            args.root.is_symlink()
            or retry_review.in_checkout(args.root / "freeze.json")
            or (args.root / "review").is_symlink()
        ):
            raise ValueError
        batch = retest_pool.load_round(args.folder, args.previous, args.candidates)
        if args.mode == "audit":
            result = assessment(batch, args.root / "review")
            print(json.dumps(result.summary(), indent=2))
            if result.index:
                key_resolution._save(
                    args.root / "review" / "retest-rulings-template.json", result.template
                )
                parser.exit(1, "불일치 또는 보류 항목의 조정이 필요합니다.\n")
        else:
            key = resolve(batch, args.root, freeze=args.mode == "freeze")
            print(
                "orders", len(key["answers"]), "rulings", len(key["rulings"]), "key", digest(key)
            )
    except (ValueError, OSError, RecursionError, RuntimeError):
        parser.exit(2, "검토자 원본, 조정표 또는 비공개 경로를 확인하세요.\n")


if __name__ == "__main__":
    main()
