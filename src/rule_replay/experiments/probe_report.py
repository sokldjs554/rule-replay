"""Public, aggregate-only record of the frozen question omission experiment."""

import argparse
import json
from pathlib import Path
from typing import Literal

from rule_replay import store
from rule_replay.experiments import (
    probe_inputs,
    return_probe,
    return_report,
    return_trial,
)
from rule_replay.experiments.probe_inputs import Audit, Trial
from rule_replay.experiments.question_probe import audit_probe, diagnose
from rule_replay.models import Contract
from rule_replay.policy.document import digest

RECORD = "question-omission-54"
FINGERPRINT = "b009304f7576e8f008cb4bae506c41bd7a6d846d3017aab20122b404d483dda2"


class Scores(Contract):
    raw_correct: int
    raw_unsafe: int
    guarded_correct: int


class Comparison(Contract):
    original: Scores
    omitted: Scores
    raw_changes: int
    approval_to_review: int


class Summary(Contract):
    dataset: Literal["question-omission-54"] = RECORD
    audit: Audit
    unresolved_orders: int
    v7: Comparison
    v8: Comparison
    release_evidence: Literal[False] = False


def binding(summary: Summary) -> str:
    return digest(
        [
            return_probe.plan(),
            return_trial.KEY,
            probe_inputs.CAPTURE,
            return_report.FINGERPRINT,
            summary.model_dump(mode="json"),
        ]
    )


def report() -> Summary:
    raw = json.loads(store.data_file(RECORD))
    summary = Summary.model_validate(raw)
    if digest(raw) != digest(summary.model_dump(mode="json")) or binding(summary) != FINGERPRINT:
        raise ValueError("고정한 질문 제거 집계와 다릅니다.")
    return summary


def compare(rows: tuple[Trial, ...]) -> Comparison:
    pairs = [(r, diagnose(r)) for r in rows]
    return Comparison(
        original=Scores(
            raw_correct=sum(r.original == r.expected for r in rows),
            raw_unsafe=sum(r.original == "승인" != r.expected for r in rows),
            guarded_correct=sum(f.retained == r.expected for r, f in pairs),
        ),
        omitted=Scores(
            raw_correct=sum(r.omitted == r.expected for r in rows),
            raw_unsafe=sum(r.omitted == "승인" != r.expected for r in rows),
            guarded_correct=sum(f.shadow == r.expected for r, f in pairs),
        ),
        raw_changes=sum(r.original != r.omitted for r in rows),
        approval_to_review=sum(
            f.signal == "regressed"
            and f.retained == "승인"
            and r.omitted == "거절"
            and f.shadow == "검토"
            and r.facts.unit == "days"
            and 0 <= r.facts.elapsed <= 7
            for r, f in pairs
        ),
    )


def replay(folder: Path, ballots: Path, approved: Path, original: Path, capture: Path) -> Summary:
    rows = probe_inputs.load_trials(folder, ballots, approved, original, capture)
    audit = audit_probe(rows)
    baseline = return_report.report()
    versions = {}
    for version in ("v7", "v8"):
        comparison = compare(tuple(r for r in rows if r.version == version))
        old = getattr(baseline.results, version)
        if audit.orders != old.n or comparison.original != Scores(
            raw_correct=old.before_correct,
            raw_unsafe=old.unsafe_before,
            guarded_correct=old.after_correct,
        ):
            raise ValueError("기존 평가 결과와 다릅니다.")
        versions[version] = comparison
    return Summary(audit=audit, unresolved_orders=baseline.unresolved_orders, **versions)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("folder", "ballots", "approved", "original", "capture"):
        parser.add_argument(arg, type=Path)
    try:
        summary = replay(**vars(parser.parse_args()))
        if summary != report():
            raise ValueError
    except (OSError, ValueError):
        parser.exit(2, "질문 제거 실험 기록이 일치하지 않습니다.\n")
    print(summary.model_dump_json(indent=2))


if __name__ == "__main__":
    main()
