"""Check the frozen exposure audit before opening independent offline review."""

import argparse
import json
from dataclasses import asdict
from pathlib import Path

from rule_replay import store
from rule_replay.holdout import retry_pool, return_key, return_pool
from rule_replay.holdout.exposure import audit_holdout
from rule_replay.policy.document import digest

RECORD = "retry-exposure-57"


def summarize(batch: retry_pool.Batch) -> dict:
    result = audit_holdout(batch.history, batch.candidates)
    return {
        "screening": digest(retry_pool.summary(batch)),
        "exposure": asdict(result),
        "release_evidence": False,
    }


def load_round(folder: Path, candidates: Path) -> return_key.Batch:
    batch = retry_pool.verify_round(folder, candidates)
    record = summarize(batch)
    if digest(record) != digest(json.loads(store.data_file(RECORD))):
        raise ValueError("고정한 수치 조건 감사 결과와 다릅니다.")
    if batch.screening.status != "eligible" or record["exposure"]["decision"] != "ready":
        raise ValueError("분리 검사와 수치 조건 감사를 통과한 자료만 검토할 수 있습니다.")
    orders = return_pool._load(candidates, retry_pool.CANDIDATES)
    return return_key.Batch(digest(record), orders, return_key.RETRY_PROTOCOL)


def in_checkout(destination: Path) -> bool:
    """Recognize a Git worktree file or repository metadata, including a resolved symlink."""
    for parent in destination.resolve().parents:
        marker = parent / ".git"
        if marker.is_file() or (marker / "HEAD").is_file():
            return True
    return False


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("candidates", type=Path)
    parser.add_argument("--export", type=Path, help="저장소 외부의 새 비공개 폴더")
    args = parser.parse_args()
    try:
        batch = load_round(args.folder, args.candidates)
        if args.export is not None:
            destination = args.export.resolve()
            if (
                destination.is_relative_to(Path(__file__).resolve().parents[3])
                or in_checkout(destination)
                or args.export.is_symlink()
            ):
                raise ValueError
            return_key.export(batch, destination)
    except (ValueError, OSError, RecursionError):
        parser.exit(
            2, "회차 검증 또는 검토 양식 생성에 실패했습니다. 원본과 저장 경로를 확인하세요.\n"
        )
    print("orders", len(batch.orders), "protocol", batch.protocol, "source", batch.source)


if __name__ == "__main__":
    main()
