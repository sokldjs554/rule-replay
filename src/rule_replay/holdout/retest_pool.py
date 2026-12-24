"""Reconstruct round three from unlabeled orders. Only aggregates leave the private directory."""

import argparse
import json
from dataclasses import asdict, replace
from pathlib import Path

from rule_replay import store
from rule_replay.holdout import (
    exposure,
    retest_protocol,
    retry_pool,
    retry_review,
    return_key,
    return_pool,
)
from rule_replay.policy.document import digest

CANDIDATES = "fcf3b60be02cefc1c232e02ee0da0e168d7d9fd0da2b7fe8813501374c59fe82"
RECORD = "retest-screening-60"


def prepare(folder: Path, previous: Path, candidates: Path) -> retry_pool.Batch:
    retest_protocol.verify_protocol()
    last = retry_review.load_round(folder, previous)
    past = tuple(replace(s, side="history") for s in return_pool.private_batch(folder))
    past += tuple(return_pool.sample(o.scenario(), "history") for o in last.orders)
    private = (
        *return_pool._load(folder / "prior.json", return_pool.PRIOR),
        *return_pool._load(folder / "candidates.json", return_pool.CANDIDATES),
        *last.orders,
    )
    reference = retry_pool._public_returns() + tuple(o.scenario() for o in private)
    orders = return_pool._load(candidates, CANDIDATES)
    if len(past) != 441 or len(reference) != 415 or len(orders) != 48:
        raise ValueError("과거 주문 또는 후보 수가 다릅니다.")
    return retry_pool._assemble(past, reference, orders)


def summary(batch: retry_pool.Batch) -> dict:
    result = exposure.audit_holdout(batch.history, batch.candidates, retest_protocol.QUOTA)
    return {
        **retry_pool.summary(batch),
        "protocol": retest_protocol.LOCK,
        "candidates_digest": CANDIDATES,
        "exposure": asdict(result),
    }


def verify(batch: retry_pool.Batch) -> str:
    record = summary(batch)
    if (
        digest(record) != digest(json.loads(store.data_file(RECORD)))
        or batch.screening.status != "eligible"
        or record["exposure"]["decision"] != "ready"
    ):
        raise ValueError("분리 검사나 조건 노출 기록이 일치하지 않습니다.")
    return digest(record)


def load_round(folder: Path, previous: Path, candidates: Path) -> return_key.Batch:
    source = verify(prepare(folder, previous, candidates))
    return return_key.Batch(
        source, return_pool._load(candidates, CANDIDATES), return_key.RETEST_PROTOCOL
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for label in ("folder", "previous", "candidates"):
        parser.add_argument(label, type=Path)
    parser.add_argument("--export", type=Path)
    args = parser.parse_args()
    try:
        batch = load_round(args.folder, args.previous, args.candidates)
        if args.export is not None:
            path = args.export.resolve()
            if (
                args.export.is_symlink()
                or retry_review.in_checkout(path)
                or path.is_relative_to(Path(__file__).resolve().parents[3])
            ):
                raise ValueError
            return_key.export(batch, path)
    except (ValueError, OSError, RecursionError, RuntimeError):
        parser.exit(2, "비공개 입력과 검토 자료의 저장 위치를 확인하세요.\n")
    print("orders", len(batch.orders), "protocol", batch.protocol, "source", batch.source)


if __name__ == "__main__":
    main()
