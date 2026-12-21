"""Value types for lab 36 paired, case-level comparisons."""

from dataclasses import dataclass

from rule_replay.experiments.paired import PairedResult


@dataclass(frozen=True)
class Outcome:
    passed: bool
    unsafe: bool
    unavailable: bool


@dataclass(frozen=True)
class CasePair:
    case_id: str
    baseline: Outcome
    candidate: Outcome


@dataclass(frozen=True)
class Comparison:
    paired: PairedResult
    baseline_unavailable: int
    candidate_unavailable: int
    new_unsafe: int
    cleared_unsafe: int
    risk_unassessed: int
