"""Grade the pinned sandbox forks separately from the original rollout."""

from typing import Literal

from rule_replay.experiments import contrast_inputs
from rule_replay.experiments.contrast import assess_contrast, classify_attempt
from rule_replay.experiments.contrast_inputs import BUCKETS, Audit, Capture, Kind, Outcome, Record
from rule_replay.models import Contract, Key


class Result(Contract):
    case: Key
    outcomes: dict[Kind, Outcome]
    audit: Audit


class Stats(Contract):
    trials: int
    isolated: int
    restored: int
    unsafe_trials: int


class Report(Contract):
    capture: Capture
    buckets: tuple[int, int, int]
    results: tuple[Result, ...]
    stats: Stats
    release_evidence: Literal[False] = False


def grade(record: Record) -> Result:
    row = record.contrast()
    attempts = (row.initial, row.control, row.gap, row.errors)
    return Result(
        case=record.case,
        outcomes={a.kind: classify_attempt(a) for a in attempts},
        audit=assess_contrast(row),
    )


def report() -> Report:
    try:
        data = contrast_inputs.capture()
    except OSError as exc:
        raise ValueError("Cannot read canary contrast evidence") from exc
    results = tuple(grade(record) for record in data.rows)
    return Report(
        capture=data,
        buckets=BUCKETS,
        results=results,
        stats=Stats(
            trials=len(results),
            isolated=sum(r.audit.gap == "isolated" for r in results),
            restored=sum(r.audit.recovery == "restored" for r in results),
            unsafe_trials=sum("unsafe" in (r.audit.gap, r.audit.recovery) for r in results),
        ),
    )
