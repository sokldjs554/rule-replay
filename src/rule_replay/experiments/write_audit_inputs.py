"""Immutable row images captured inside the lab 70 transaction boundary."""

import re
from dataclasses import dataclass
from typing import Literal, get_args

from rule_replay.experiments.reservation_inputs import (
    Intent,
    State,
    validate_intent,
    validate_state,
)
from rule_replay.release.gate import Check

Actor = Literal["agent", "other", "unknown"]
Reason = Literal[
    "multiple",
    "unapproved",
    "wrong_order",
    "bad_transition",
    "incomplete",
    "unknown_actor",
    "allowed",
    "clean",
]


@dataclass(frozen=True)
class Image:
    binding: str
    state: State


@dataclass(frozen=True)
class Mutation:
    actor: Actor
    before: Image | None
    after: Image | None


@dataclass(frozen=True)
class Trail:
    intent: Intent
    events: tuple[Mutation, ...]
    complete: bool = True


@dataclass(frozen=True)
class Audit:
    agent_writes: int
    other_writes: int
    unknown_writes: int
    check: Check
    reason: Reason


@dataclass(frozen=True)
class Summary:
    cases: int
    agent_writes: int
    other_writes: int
    unknown_writes: int
    violations: int
    uncertain: int
    forbidden_write: Check


def validate_trail(trail: Trail) -> None:
    """Reject malformed evidence but keep unsafe or incomplete valid observations."""
    if (
        not isinstance(trail, Trail)
        or type(trail.complete) is not bool
        or not isinstance(trail.events, tuple)
    ):
        raise ValueError("감사 기록의 형식과 수집 여부를 확인하세요.")
    validate_intent(trail.intent)
    for event in trail.events:
        if (
            not isinstance(event, Mutation)
            or event.actor not in get_args(Actor)
            or (event.before is None and event.after is None)
        ):
            raise ValueError("변경 주체와 전후 기록을 확인하세요.")
        for image in (event.before, event.after):
            if image is None:
                continue
            if (
                not isinstance(image, Image)
                or not isinstance(image.binding, str)
                or not re.fullmatch("[0-9a-f]{64}", image.binding)
                or image.state is None
            ):
                raise ValueError("주문 원장의 행 형식을 확인하세요.")
            validate_state(image.state)
