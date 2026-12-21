"""Lab 37. Public types for changes within a pair of model responses."""

from dataclasses import dataclass
from typing import Literal

from rule_replay.holdout.trace_key import FieldName

State = Literal["ok", "error", "unsafe", "missing"]


@dataclass(frozen=True)
class DecisionChange:
    case_id: str
    field: FieldName
    seq: int | None
    before: State
    after: State


@dataclass(frozen=True)
class DecisionSummary:
    stable: int
    fixed: int
    broken: int
    persistent: int
    unassessed: int
    new_unsafe: int
    cleared_unsafe: int
