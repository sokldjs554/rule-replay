"""Lab 65. Only the original request and bounded I/O callbacks reach the learner."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

from rule_replay.experiments.reservation_inputs import (
    Intent,
    State,
    validate_intent,
    validate_state,
)

Action = Literal["confirm", "retry", "review"]
Reason = Literal[
    "matched",
    "available",
    "exhausted",
    "missing",
    "changed",
    "occupied",
    "unverified",
    "locked",
    "timeout",
]


@dataclass(frozen=True)
class Decision:
    action: Action
    reason: Reason


Probe = Callable[[], State | None]
Retry = Callable[[], None]
Recovery = Callable[[Intent, Probe, Retry], Decision]


def validate_decision_input(intent: Intent, state: State | None, *, retried: bool) -> None:
    validate_intent(intent)
    validate_state(state)
    if type(retried) is not bool:
        raise ValueError("재시도 여부를 확인하세요.")


def validate_recovery_input(intent: Intent, probe: Probe, retry: Retry) -> None:
    validate_intent(intent)
    if not callable(probe) or not callable(retry):
        raise ValueError("조회와 재시도 함수를 확인하세요.")
