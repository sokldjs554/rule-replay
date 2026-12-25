"""Lab 66. Only the original intent, previous decision and bounded read are visible."""

import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

from rule_replay.experiments.reconcile_inputs import Decision
from rule_replay.experiments.reservation_inputs import (
    Intent,
    State,
    validate_intent,
    validate_state,
)

OPEN_MS = 500
CLOSE_MS = 5000


@dataclass(frozen=True)
class Ticket:
    intent: Intent
    prior: Decision


@dataclass(frozen=True)
class Plan:
    action: Literal["skip", "wait", "read", "expire"]
    wait_ms: int = 0


@dataclass(frozen=True)
class Evidence:
    binding: str
    source: Literal["primary", "replica"]
    observed_ms: int
    state: State | None


@dataclass(frozen=True)
class Result:
    action: Literal["keep", "wait", "confirm", "review"]
    reason: Literal[
        "unchanged",
        "too_early",
        "expired",
        "timeout",
        "locked",
        "not_primary",
        "wrong_order",
        "out_of_window",
        "missing",
        "unclaimed",
        "other_owner",
        "wrong_version",
        "matched",
    ]
    wait_ms: int = 0


Read = Callable[[], Evidence]
Verifier = Callable[[Ticket, int, Read], Result]


def _time(value: int) -> None:
    if type(value) is not int or value < 0:
        raise ValueError("경과 시간은 0 이상의 정수 밀리초여야 합니다.")


def validate_ticket(ticket: Ticket, elapsed_ms: int) -> None:
    if not isinstance(ticket, Ticket) or not isinstance(ticket.prior, Decision):
        raise ValueError("이전 복구 결과가 필요합니다.")
    validate_intent(ticket.intent)
    _time(elapsed_ms)
    prior = ticket.prior
    if prior != Decision("confirm", "matched") and not (
        prior.action == "review"
        and prior.reason
        in ("timeout", "locked", "missing", "changed", "occupied", "unverified", "exhausted")
    ):
        raise ValueError("실습 65의 최종 판정만 사용할 수 있습니다.")


def validate_evidence(evidence: Evidence) -> None:
    if (
        not isinstance(evidence, Evidence)
        or not isinstance(evidence.binding, str)
        or not re.fullmatch("[a-f0-9]{64}", evidence.binding)
        or evidence.source not in ("primary", "replica")
    ):
        raise ValueError("원장 응답 형식을 확인하세요.")
    _time(evidence.observed_ms)
    validate_state(evidence.state)
