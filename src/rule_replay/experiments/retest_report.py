"""Verify the held-out comparison and expose aggregate measurements only."""

import argparse
import json
from pathlib import Path
from typing import Literal

from rule_replay import store
from rule_replay.experiments import independent_retry, retest_capture, retest_trial
from rule_replay.experiments.residual import audit_candidate
from rule_replay.experiments.residual_inputs import Summary
from rule_replay.experiments.retest import assess_retest
from rule_replay.experiments.retest_inputs import Retest
from rule_replay.holdout import (
    retest_pool,
    retest_protocol,
    retest_review,
    return_key,
    return_pool,
)
from rule_replay.models import Contract
from rule_replay.policy.document import digest

RECORD = "retest-60"
FINGERPRINT = "554676ae8c2e6244fc706a2135f4b8cb0bf423dbb87dee457b38cd06eb0fddec"


class Usage(Contract):
    calls: int
    inputs: int
    outputs: int
    unparsed: int
    unknown_tokens: int


class Votes(Contract):
    total: int
    paired: int
    same: int
    deferred: int
    disagree: int
    kappa: str | None


class Review(Contract):
    versions: dict[return_key.Version, Votes]
    agreed_orders: int
    issues: int
    release_evidence: Literal[False]


class Counts(Contract):
    before: int
    after: int
    repeat_denials: int


class Segments(Contract):
    overall: Counts
    seen: Counts
    novel: Counts


class Report(Contract):
    dataset: Literal["retest-60"] = RECORD
    protocol: str
    freeze: str
    capture: str
    original: Usage
    retry: Usage
    review: Review
    audit: Summary
    result: Retest
    v7: Segments
    v8: Segments
    release_evidence: Literal[False] = False


def replay(folder: Path, previous: Path, candidates: Path, root: Path) -> Report:
    pool = retest_pool.prepare(folder, previous, candidates)
    batch = return_key.Batch(
        retest_pool.verify(pool),
        return_pool._load(candidates, retest_pool.CANDIDATES),
        return_key.RETEST_PROTOCOL,
    )
    retest_capture.check_freeze(batch, root)
    raw = independent_retry._text(root / "capture.jsonl")
    lines = (json.loads(line, object_pairs_hook=return_key._unique) for line in raw.splitlines())
    requests, usage = independent_retry.read_trace(
        batch, lines, protocol=retest_protocol.LOCK, freeze=retest_capture.FREEZE
    )
    review = {}

    def labels():
        key = retest_review.resolve(batch, root)
        retest_capture.check_freeze(batch, root)
        review.update(key["before_adjudication"])
        return {(r["order_id"], v): r[v] for r in key["answers"] for v in ("v7", "v8")}

    rows = retest_trial.compare(batch, requests, labels)
    result = assess_retest(pool.history, rows)

    def counts(part):
        return Counts(
            before=sum(t.prior.shadow == t.prior.expected for t in part),
            after=sum(t.candidate == t.prior.expected for t in part),
            repeat_denials=sum(t.prior.called and t.prior.reply == "거절" for t in part),
        )

    def segments(version):
        known = {getattr(p, version) for p in pool.history}
        current = [t for t in rows if t.prior.version == version]
        return Segments(
            overall=counts(current),
            seen=counts([t for t in current if t.prior.facts in known]),
            novel=counts([t for t in current if t.prior.facts not in known]),
        )

    return Report(
        protocol=retest_protocol.LOCK,
        freeze=retest_capture.FREEZE,
        capture=digest(raw),
        original=Usage(**usage["original"]),
        retry=Usage(**usage["retry"]),
        review=Review.model_validate(review),
        audit=audit_candidate(rows),
        result=result,
        v7=segments("v7"),
        v8=segments("v8"),
    )


def report() -> Report:
    data = json.loads(store.data_file(RECORD), object_pairs_hook=return_key._unique)
    if digest(data) != FINGERPRINT:
        raise ValueError("독립 재평가 기록이 다릅니다.")
    result = Report.model_validate(data)
    screening = json.loads(store.data_file(retest_pool.RECORD))
    if (
        result.freeze != retest_capture.FREEZE
        or result.protocol != retest_protocol.LOCK
        or result.result.v8.novel.n != screening["exposure"]["novel_v8"]
        or result.audit.orders != screening["candidates"]
    ):
        raise ValueError("평가 회차가 다릅니다.")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--verify", nargs=4, type=Path, metavar=("HISTORY", "PREVIOUS", "ORDERS", "RUN")
    )
    args = parser.parse_args()
    try:
        result = report()
        if args.verify and replay(*args.verify) != result:
            raise ValueError
        print(result.model_dump_json(indent=2))
    except (OSError, ValueError, RecursionError, StopIteration, KeyError, TypeError):
        parser.exit(2, "확정 기록, 실행 순서, 집계 결과를 확인하세요.\n")


if __name__ == "__main__":
    main()
