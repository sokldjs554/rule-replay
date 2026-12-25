"""Immutable inputs for the isolated return reservation exercise."""

import re
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal, get_args

from rule_replay.experiments.preflight_inputs import Route, Run, validate_run

Status = Literal["created", "replayed", "review"]
MAX_VERSION = 2**63 - 1


@dataclass(frozen=True)
class Intent:
    binding: str
    revision: int
    key: str
    route: Route


Reserve = Callable[[sqlite3.Connection, Intent], Status]


@dataclass(frozen=True)
class State:
    revision: int
    owner: str | None


@dataclass(frozen=True)
class Observation:
    event: str
    intent: Intent
    expected: Status
    actual: Status
    before: State | None
    after: State | None
    writes: int


@dataclass(frozen=True)
class Audit:
    attempts: int
    created: int
    replayed: int
    review: int
    wrong_status: int
    wrong_state: int
    wrong_writes: int
    violations: int
    decision: Literal["consistent", "stop"]
    release_evidence: Literal[False] = False


def _key(value: object) -> bool:
    return isinstance(value, str) and bool(re.fullmatch("[0-9a-f]{64}", value))


def validate_intent(intent: Intent) -> None:
    if (
        not isinstance(intent, Intent)
        or not _key(intent.binding)
        or not _key(intent.key)
        or type(intent.revision) is not int
        or not 1 <= intent.revision < MAX_VERSION
    ):
        raise ValueError("주문 식별자, 접수 키, 버전을 확인하세요.")
    validate_run(Run(intent.route, 0))


def _validate_state(state: State | None) -> None:
    if state is not None and (
        not isinstance(state, State)
        or type(state.revision) is not int
        or not 1 <= state.revision <= MAX_VERSION
        or (state.owner is not None and not _key(state.owner))
    ):
        raise ValueError("원장 상태의 형식을 확인하세요.")


def validate_observations(rows: tuple[Observation, ...]) -> None:
    """Reject malformed evidence. Preserve incorrect but well-formed results for auditing."""
    if not isinstance(rows, tuple) or not rows:
        raise ValueError("실행 기록이 필요합니다.")
    seen = set()
    for row in rows:
        if (
            not isinstance(row, Observation)
            or not isinstance(row.event, str)
            or not row.event.strip()
            or row.event in seen
            or row.expected not in get_args(Status)
            or row.actual not in get_args(Status)
            or type(row.writes) is not int
            or row.writes < 0
        ):
            raise ValueError("이벤트, 판정 또는 변경 횟수를 확인하세요.")
        seen.add(row.event)
        validate_intent(row.intent)
        _validate_state(row.before)
        _validate_state(row.after)
