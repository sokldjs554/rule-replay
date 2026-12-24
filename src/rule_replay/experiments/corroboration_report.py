"""Aggregate a fixed offline replay. No inference, external writes or release authority."""

import argparse
import json
from collections import Counter
from dataclasses import replace
from datetime import timedelta
from pathlib import Path
from typing import Literal

from rule_replay import store
from rule_replay.experiments import corroboration_trial, residual_report
from rule_replay.experiments.corroboration import propose, rebuild_window
from rule_replay.experiments.corroboration_inputs import Proposal, Reason, Source, Trace
from rule_replay.experiments.residual import audit_candidate
from rule_replay.experiments.residual_inputs import Summary, Trial
from rule_replay.models import KST, Contract
from rule_replay.policy.document import digest

RECORD = "corroboration-59"
FINGERPRINT = "7d73548963a561508da4bcb77e8714d69327bd59db3c5f4616975d10b1b45e90"


class Scores(Contract):
    total: int
    before: int
    after: int


class Check(Contract):
    reason: Reason
    reviewed: int
    proposed: int


class Report(Contract):
    dataset: Literal["corroboration-59"] = RECORD
    v7: Scores
    v8: Scores
    verified_windows: int
    retained: int
    audit: Summary
    controls: tuple[Check, ...]
    release_evidence: Literal[False] = False


def _faults(source: Source) -> dict[Reason, Source | None]:
    """Perturb one input at a time, without changing the original evidence or the trace."""
    other = ("0" if source.binding[0] != "0" else "1") + source.binding[1:]
    return {
        "missing_source": None,
        "wrong_source": replace(source, binding=other),
        "unconfirmed": replace(
            source, effective_from=source.requested.astimezone(KST).date() + timedelta(days=1)
        ),
        "conflict": replace(
            source, limit=source.limit + 1 if source.limit < 9999 else source.limit - 1
        ),
    }


def _scores(trials: tuple[Trial, ...], version: str) -> Scores:
    items = [t for t in trials if t.prior.version == version]
    return Scores(
        total=len(items),
        before=sum(t.prior.shadow == t.prior.expected for t in items),
        after=sum(t.candidate == t.prior.expected for t in items),
    )


def replay(folder: Path, candidates: Path, run: Path) -> Report:
    reviewed = Counter()
    proposed = Counter()
    retained = 0
    verified = 0

    def route(trace: Trace, source: Source | None) -> Proposal:
        nonlocal verified, retained
        if source is None or rebuild_window(source) != trace.facts:
            raise ValueError("고정된 실행 기록과 복원한 기한이 다릅니다.")
        verified += 1
        original = propose(trace, source)
        retained += original.outcome == trace.shadow
        # Select controls from observable events alone, including any failed repair.
        if trace.original == trace.reply == "거절" and trace.called and trace.shadow == "검토":
            for reason, altered in _faults(source).items():
                result = propose(trace, altered)
                reviewed[reason] += result.reason == reason and result.outcome == "검토"
                proposed[reason] += result.outcome == "승인"
        return original

    rows = corroboration_trial.scored_trials(folder, candidates, run, route)
    return Report(
        v7=_scores(rows, "v7"),
        v8=_scores(rows, "v8"),
        verified_windows=verified,
        retained=retained,
        audit=audit_candidate(rows),
        controls=tuple(
            Check(reason=r, reviewed=n, proposed=proposed[r]) for r, n in sorted(reviewed.items())
        ),
    )


def binding(data: dict) -> str:
    return digest([RECORD, residual_report.FINGERPRINT, data])


def report() -> Report:
    data = json.loads(store.data_file(RECORD))
    if binding(data) != FINGERPRINT:
        raise ValueError("근거 대조 집계가 변경됐습니다.")
    result = Report.model_validate(data)
    previous = residual_report.report()
    for version in ("v7", "v8"):
        scores = getattr(result, version)
        baseline = getattr(previous, version)
        if (
            scores.total != previous.observed.orders
            or scores.before != baseline.diagnoses["correct"]
        ):
            raise ValueError("기존 실측 결과와 집계가 다릅니다.")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", nargs=3, type=Path, metavar=("HISTORY", "CANDIDATES", "RUN"))
    args = parser.parse_args()
    try:
        frozen = report()
        if args.verify and replay(*args.verify) != frozen:
            raise ValueError
    except (ValueError, OSError, RecursionError, KeyError, TypeError, StopIteration):
        parser.exit(2, "근거 대조 집계와 고정 기록을 확인하세요.\n")
    print(frozen.model_dump_json(indent=2))


if __name__ == "__main__":
    main()
