"""Reproduce selective retries offline and expose only the pinned aggregate."""

import argparse
import json
from pathlib import Path
from typing import Literal

from rule_replay import store
from rule_replay.experiments import deadline_report, retry_inputs, return_inputs, return_trial
from rule_replay.experiments.retry_inputs import Report
from rule_replay.experiments.retry_policy import audit_retries, reconsider
from rule_replay.experiments.safeguard import check_prediction
from rule_replay.models import Contract
from rule_replay.policy.document import digest

RECORD = "selective-retry-56"
FINGERPRINT = "047856780bb4304f447d1b74c172528f746df910427be87697a4e02817c2b9db"


class Comparison(Contract):
    blanket_correct: int
    skipped_regressions: int
    skipped_new_unsafe: int
    extra_input: int
    extra_output: int


class Summary(Contract):
    dataset: Literal["selective-retry-56"] = RECORD
    results: Report
    v7: Comparison
    v8: Comparison
    original_input: int
    original_output: int
    release_evidence: Literal[False] = False


def binding(summary: Summary) -> str:
    return digest(
        [RECORD, deadline_report.FINGERPRINT, return_trial.KEY, summary.model_dump(mode="json")]
    )


def report() -> Summary:
    raw = json.loads(store.data_file(RECORD))
    summary = Summary.model_validate(raw)
    if digest(raw) != digest(summary.model_dump(mode="json")) or binding(summary) != FINGERPRINT:
        raise ValueError("선택적 재질의 집계가 고정 기록과 다릅니다.")
    return summary


def replay(folder: Path, ballots: Path, approved: Path, original: Path, capture: Path) -> Summary:
    requests = retry_inputs.load_requests(folder, original, capture)
    run = retry_inputs.replay(
        requests, reconsider, lambda: return_inputs._answers(folder, ballots, approved)
    )
    audit = audit_retries(run.rows)
    previous = deadline_report.report()
    comparisons = {}
    for version in ("v7", "v8"):
        pairs = [(r, t) for r, t in zip(requests, run.rows, strict=True) if r.version == version]
        used = [r for r, t in pairs if t.called]
        skipped = [(r, t) for r, t in pairs if not t.called]
        correct = sum(
            check_prediction(r.facts, r.assisted).outcome == t.expected for r, t in pairs
        )
        counts = getattr(audit, version)
        prior = getattr(previous, version)
        if (
            counts.n != len(pairs)
            or counts.attempts != len(used)
            or counts.before_correct != prior.original.guarded_correct
            or correct != prior.assisted.guarded_correct
        ):
            raise ValueError("판본별 집계가 기존 기록과 다릅니다.")
        comparisons[version] = Comparison(
            blanket_correct=correct,
            skipped_regressions=sum(
                t.baseline.outcome == t.expected == t.shadow
                and check_prediction(r.facts, r.assisted).outcome != t.expected
                for r, t in skipped
            ),
            skipped_new_unsafe=sum(
                t.expected != "승인" and r.original != "승인" and r.assisted == "승인"
                for r, t in skipped
            ),
            extra_input=sum(r.input_tokens for r in used),
            extra_output=sum(r.output_tokens for r in used),
        )
    if (
        sum(v.extra_input for v in comparisons.values()) != run.extra_input_tokens
        or sum(v.extra_output for v in comparisons.values()) != run.extra_output_tokens
    ):
        raise ValueError("호출 기록과 추가 토큰 수가 다릅니다.")
    baseline = return_inputs._capture(original).responses
    return Summary(
        results=audit,
        **comparisons,
        original_input=sum(r.input_tokens for r in baseline),
        original_output=sum(r.output_tokens for r in baseline),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("folder", "ballots", "approved", "original", "capture"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    try:
        summary = replay(**vars(args))
        if summary != report():
            raise ValueError
    except (ValueError, OSError, RecursionError):
        parser.exit(2, "선택적 재질의 원본 또는 집계가 일치하지 않습니다.\n")
    print(summary.model_dump_json(indent=2))


if __name__ == "__main__":
    main()
