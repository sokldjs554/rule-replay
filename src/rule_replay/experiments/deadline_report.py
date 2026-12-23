"""Verify and publish only aggregate counts for the frozen deadline comparison."""

import argparse
import json
from pathlib import Path
from typing import Literal

from rule_replay import store
from rule_replay.experiments import deadline_inputs, deadline_trial, return_report, return_trial
from rule_replay.experiments.deadline import audit_deadlines
from rule_replay.experiments.deadline_inputs import Observation, Report
from rule_replay.experiments.probe_report import Scores
from rule_replay.experiments.question_probe import diagnose
from rule_replay.models import Contract
from rule_replay.policy.document import digest

RECORD = "deadline-comparison-55"
FINGERPRINT = "41f818afd2bfaab18f98fc204da5f810c90544b435d18dd52def36934dd79064"


class Comparison(Contract):
    original: Scores
    assisted: Scores
    approval_to_review: int


class Summary(Contract):
    dataset: Literal["deadline-comparison-55"] = RECORD
    results: Report
    v7: Comparison
    v8: Comparison
    release_evidence: Literal[False] = False


def binding(summary: Summary) -> str:
    return digest(
        [
            deadline_trial.plan(),
            return_trial.KEY,
            deadline_inputs.CAPTURE,
            return_report.FINGERPRINT,
            summary.model_dump(mode="json"),
        ]
    )


def report() -> Summary:
    raw = json.loads(store.data_file(RECORD))
    summary = Summary.model_validate(raw)
    if digest(raw) != digest(summary.model_dump(mode="json")) or binding(summary) != FINGERPRINT:
        raise ValueError("고정한 기한 비교 집계와 다릅니다.")
    return summary


def compare(rows: tuple[Observation, ...]) -> Comparison:
    pairs = [(r, diagnose(r.as_probe())) for r in rows]
    return Comparison(
        original=Scores(
            raw_correct=sum(r.original == r.expected for r in rows),
            raw_unsafe=sum(r.original == "승인" != r.expected for r in rows),
            guarded_correct=sum(f.retained == r.expected for r, f in pairs),
        ),
        assisted=Scores(
            raw_correct=sum(r.assisted == r.expected for r in rows),
            raw_unsafe=sum(r.assisted == "승인" != r.expected for r in rows),
            guarded_correct=sum(f.shadow == r.expected for r, f in pairs),
        ),
        approval_to_review=sum(
            f.signal == "regressed"
            and f.retained == "승인"
            and r.assisted == "거절"
            and f.shadow == "검토"
            for r, f in pairs
        ),
    )


def replay(folder: Path, ballots: Path, approved: Path, original: Path, capture: Path) -> Summary:
    rows = deadline_inputs.load_observations(folder, ballots, approved, original, capture)
    results = audit_deadlines(rows)
    baseline = return_report.report()
    versions = {}
    for version in ("v7", "v8"):
        comparison = compare(tuple(r for r in rows if r.version == version))
        old = getattr(baseline.results, version)
        if results.audit.orders != old.n or comparison.original != Scores(
            raw_correct=old.before_correct,
            raw_unsafe=old.unsafe_before,
            guarded_correct=old.after_correct,
        ):
            raise ValueError("기존 평가와 일치하지 않습니다.")
        versions[version] = comparison
    return Summary(results=results, **versions)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("folder", "ballots", "approved", "original", "capture"):
        parser.add_argument(field, type=Path)
    args = parser.parse_args()
    try:
        summary = replay(**vars(args))
        if summary != report():
            raise ValueError
    except (OSError, ValueError):
        parser.exit(2, "기한 비교 실험 원본 또는 집계가 일치하지 않습니다.\n")
    print(summary.model_dump_json(indent=2))


if __name__ == "__main__":
    main()
