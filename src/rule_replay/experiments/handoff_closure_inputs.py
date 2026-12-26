"""Lab 72. The source revision and the order of delivery are independent."""

import re
from dataclasses import dataclass, field
from typing import Literal, get_args

from rule_replay.experiments.handoff_inputs import Event, Notice, ticket_for, validate_notice
from rule_replay.release.gate import Check

Status = Literal["resolved", "pending", "disputed", "unknown"]


@dataclass(frozen=True)
class Update:
    seq: int
    notice: Notice = field(repr=False)


@dataclass(frozen=True)
class History:
    event: Event = field(repr=False)
    through: int | None
    updates: tuple[Update, ...]


@dataclass(frozen=True)
class Finding:
    status: Status
    reason: str


@dataclass(frozen=True)
class Outcome:
    incident: str = field(repr=False)
    claimed: bool
    status: Status


@dataclass(frozen=True)
class Summary:
    cases: int
    resolved: int
    pending: int
    disputed: int
    unknown: int
    unsupported: int
    complete: bool
    false_completion: Check


def validate_history(history: History) -> None:
    """Validate types, retaining duplicate deliveries and source inconsistencies."""
    if not isinstance(history, History) or not isinstance(history.updates, tuple):
        raise ValueError("이관 보고 이력 형식을 확인하세요.")
    ticket_for(history.event)
    if history.through is not None and (type(history.through) is not int or history.through < 0):
        raise ValueError("원본의 마지막 순번을 확인하세요.")
    for u in history.updates:
        if (
            not isinstance(u, Update)
            or type(u.seq) is not int
            or u.seq < 1
            or not isinstance(u.notice, Notice)
        ):
            raise ValueError("보고 순번과 내용을 확인하세요.")
        validate_notice(u.notice)


def validate_incident(value: str) -> None:
    if not isinstance(value, str) or not re.fullmatch("[0-9a-f]{64}", value):
        raise ValueError("사건 번호 형식을 확인하세요.")


def validate_outcome(row: Outcome) -> None:
    if (
        not isinstance(row, Outcome)
        or type(row.claimed) is not bool
        or row.status not in get_args(Status)
    ):
        raise ValueError("완료 표시와 독립 판정을 확인하세요.")
    validate_incident(row.incident)
