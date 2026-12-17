"""실습 12. resolve_transition의 본문을 직접 작성하세요."""

from dataclasses import dataclass
from datetime import date
from typing import Literal, Self

from pydantic import model_validator

from rule_replay.models import Contract, Outcome

Version = Literal["old", "new"]
Reason = Literal[
    "before_effective",
    "new_order",
    "existing_orders",
    "new_orders_only",
    "consensus",
    "conflict",
    "needs_review",
    "missing",
]


class TransitionInput(Contract):
    """한국 날짜와 동일한 반품 신청에 대한 두 판본의 독립 판정."""

    purchased_on: date
    requested_on: date
    effective_on: date
    transition: Literal["existing_orders", "new_orders_only", "unspecified"]
    old: Outcome | None
    new: Outcome | None

    @model_validator(mode="after")
    def chronological(self) -> Self:
        if self.purchased_on > self.requested_on:
            raise ValueError("신청일은 구매일보다 빠를 수 없습니다.")
        return self


@dataclass(frozen=True)
class Resolution:
    outcome: Outcome
    candidates: tuple[Version, ...]
    reason: Reason


def resolve_transition(case: TransitionInput) -> Resolution:
    """적용 가능한 판본과 최종 판정, 그 근거를 반환하세요. 규칙은 README에 있습니다."""
    candidates: tuple[Version, ...]
    reason: Reason
    if case.requested_on < case.effective_on:
        candidates, reason = ("old",), "before_effective"
    elif case.purchased_on >= case.effective_on:
        candidates, reason = ("new",), "new_order"
    elif case.transition == "existing_orders":
        candidates, reason = ("new",), "existing_orders"
    elif case.transition == "new_orders_only":
        candidates, reason = ("old",), "new_orders_only"
    else:
        candidates, reason = ("old", "new"), "consensus"

    outcomes = tuple(case.old if version == "old" else case.new for version in candidates)
    if None in outcomes:
        return Resolution("검토", candidates, "missing")
    if "검토" in outcomes:
        return Resolution("검토", candidates, "needs_review")
    if outcomes[0] != outcomes[-1]:
        return Resolution("검토", candidates, "conflict")
    return Resolution(outcomes[0], candidates, reason)
