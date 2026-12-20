"""Contracts for scoring one prediction per independently labelled field."""

from dataclasses import dataclass
from typing import Literal

from rule_replay.holdout.answer_key import audit_labels
from rule_replay.holdout.trace_key import FieldName, Value, Votes


@dataclass(frozen=True)
class Trial:
    case_id: str
    field: FieldName
    expected: str | tuple[int, ...]
    actual: Value
    eligible: tuple[int, ...] = ()


@dataclass(frozen=True)
class Finding:
    case_id: str
    field: FieldName
    status: Literal["match", "mismatch", "unavailable"]
    unsafe: bool = False
    missed: tuple[int, ...] = ()
    extra: tuple[int, ...] = ()


@dataclass(frozen=True)
class Score:
    fields: int
    matched: int
    unavailable: int
    cases: int
    exact_cases: int
    unsafe_cases: int
    missed_uses: int
    extra_uses: int


def validate(rows: tuple[Trial, ...]) -> None:
    """Reuse lab 34's structural constraints. Only the prediction may be absent."""
    if not isinstance(rows, tuple) or any(
        not isinstance(row, Trial) or row.expected is None for row in rows
    ):
        raise ValueError("각 행에 확정된 기대값이 필요합니다.")
    audit_labels(tuple(Votes(r.case_id, r.field, r.expected, r.actual, r.eligible) for r in rows))
