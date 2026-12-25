"""Lab 67. A review has no privileged final state or scenario identifier."""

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


@dataclass(frozen=True)
class Review:
    intent: Intent
    prior: Decision
    retries: int


@dataclass(frozen=True)
class Plan:
    action: Literal["recover", "handoff"]
    reason: Literal["unverified", "occupied", "changed", "missing", "exhausted", "locked"]


@dataclass(frozen=True)
class Proof:
    binding: str
    source: Literal["primary", "replica"]
    state: State | None


@dataclass(frozen=True)
class Outcome:
    action: Literal["confirm", "handoff"]
    reason: Literal[
        "unverified",
        "occupied",
        "changed",
        "missing",
        "exhausted",
        "locked",
        "timeout",
        "not_primary",
        "wrong_order",
        "empty",
        "matched",
    ]


Claim = Callable[[], bool]
Read = Callable[[], Proof]
Resolver = Callable[[Review, Claim, Read], Outcome]


def validate_review(review: Review) -> None:
    if not isinstance(review, Review) or not isinstance(review.prior, Decision):
        raise ValueError("이전 검토 기록이 필요합니다.")
    validate_intent(review.intent)
    if (
        review.prior.action != "review"
        or review.prior.reason
        not in ("unverified", "occupied", "changed", "missing", "exhausted", "locked")
        or type(review.retries) is not int
        or review.retries not in (0, 1)
    ):
        raise ValueError("실습 66 이후 남은 검토 사유와 사용한 재시도 횟수를 확인하세요.")


def validate_proof(proof: Proof) -> None:
    if (
        not isinstance(proof, Proof)
        or proof.source not in ("primary", "replica")
        or not isinstance(proof.binding, str)
        or len(proof.binding) != 64
        or any(char not in "0123456789abcdef" for char in proof.binding)
    ):
        raise ValueError("원장 응답 형식을 확인하세요.")
    validate_state(proof.state)
