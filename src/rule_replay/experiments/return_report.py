"""Publish one pinned aggregate. Private replays require the original evidence."""

import argparse
import json
from pathlib import Path
from typing import Literal

from rule_replay import store
from rule_replay.experiments import return_inputs, return_trial
from rule_replay.experiments.return_eval import evaluate_round
from rule_replay.experiments.return_inputs import Report
from rule_replay.holdout.return_pool import STRATA
from rule_replay.models import Contract
from rule_replay.policy.document import digest

RECORD = "return-holdout-53"
FINGERPRINT = "693cee7ce47cf11d579fb0ffde2b1701ebbd52e02920f78622fb6260dc0bbcb3"


class Summary(Contract):
    dataset: Literal["return-holdout-53"] = RECORD
    model: Literal["Qwen2.5-0.5B-Instruct Q4_K_M"] = "Qwen2.5-0.5B-Instruct Q4_K_M"
    primary: Literal["v8"] = "v8"
    unresolved_orders: int
    denied_to_review: int
    results: Report
    release_evidence: Literal[False] = False


def binding(summary: Summary) -> str:
    return digest(
        [
            return_trial.ROUND,
            return_trial.KEY,
            return_inputs.CAPTURE,
            summary.model_dump(mode="json"),
        ]
    )


def report() -> Summary:
    """The API and showcase only need the public summary, never the private orders."""
    raw = json.loads(store.data_file(RECORD))
    summary = Summary.model_validate(raw)
    if digest(raw) != digest(summary.model_dump(mode="json")) or binding(summary) != FINGERPRINT:
        raise ValueError("고정한 독립 평가 기록과 다릅니다.")
    return summary


def replay(folder: Path, ballots: Path, approved: Path, capture: Path) -> Summary:
    rows = return_inputs.load_rows(folder, ballots, approved, capture)
    result = evaluate_round(rows)
    if (
        (result.v7.n, result.v8.n) != (48, 48)
        or tuple(s.group for s in result.segments) != STRATA
        or any((s.v7.n, s.v8.n) != (8, 8) for s in result.segments)
    ):
        raise ValueError("고정한 여섯 구간의 범위가 다릅니다.")
    return Summary(
        unresolved_orders=len(
            {r.order_id for r in rows if r.after is not None and r.after != r.expected}
        ),
        denied_to_review=sum(
            (r.expected, r.before, r.after) == ("승인", "거절", "검토") for r in rows
        ),
        results=result,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("folder", "ballots", "approved", "capture"):
        parser.add_argument(field, type=Path)
    args = parser.parse_args()
    try:
        summary = replay(**vars(args))
        if binding(summary) != binding(report()):
            raise ValueError
    except (ValueError, OSError):
        parser.exit(2, "원본 또는 평가 결과가 고정 기록과 다릅니다.\n")
    print(summary.model_dump_json(indent=2))


if __name__ == "__main__":
    main()
