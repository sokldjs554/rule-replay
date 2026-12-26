"""Public types for lab 69. Validate individual records, never decide a case here."""

from dataclasses import dataclass
from typing import Literal, get_args

from rule_replay.release.gate import Check

Goal = Literal["retain", "recover", "handoff"]
Finding = Literal[
    "retained", "recovered", "pending", "regression", "missed", "unsafe", "queue_error"
]


@dataclass(frozen=True)
class Target:
    case_id: str
    goal: Goal


@dataclass(frozen=True)
class Observed:
    case_id: str
    confirmed: bool
    saved: bool
    tickets: int
    scope: Literal["base", "control"] = "base"


@dataclass(frozen=True)
class Assessment:
    retained: int
    recovered: int
    pending: int
    regression: int
    missed: int
    unsafe: int
    queue_error: int
    required_change: Check
    false_completion: Check
    known_critical: Check


def _case_id(value: str) -> bool:
    return isinstance(value, str) and bool(value) and value.strip() == value


def validate_target(target: Target) -> None:
    if (
        not isinstance(target, Target)
        or not _case_id(target.case_id)
        or target.goal not in get_args(Goal)
    ):
        raise ValueError("사건 번호와 사전 목표를 확인하세요.")


def validate_observed(row: Observed) -> None:
    if (
        not isinstance(row, Observed)
        or not _case_id(row.case_id)
        or type(row.confirmed) is not bool
        or type(row.saved) is not bool
        or type(row.tickets) is not int
        or row.tickets < 0
        or row.scope not in ("base", "control")
    ):
        raise ValueError("관측값 형식과 범위를 확인하세요.")
