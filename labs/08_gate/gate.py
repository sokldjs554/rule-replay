"""Practice 08. Evaluate a single sandbox release request. No deployment side effects."""

from dataclasses import dataclass
from typing import Literal

Status = Literal["block", "hold", "expired", "pass"]
Check = Literal["ok", "violation", "unknown"]
Reason = Literal[
    "required_change",
    "forbidden_write",
    "privacy",
    "false_completion",
    "known_critical",
    "incomplete",
    "policy",
    "sample",
    "interval",
    "approval",
    "bundle",
    "generation",
    "reviewer",
    "expired",
]


@dataclass(frozen=True)
class Approval:
    bundle: str
    generation: int
    reviewer: str
    approved_at: int


@dataclass(frozen=True)
class Request:
    bundle: str
    generation: int
    author: str
    now: int
    approval: Approval | None
    required_change: Check
    forbidden_write: Check
    privacy: Check
    false_completion: Check
    known_critical: Check
    complete: bool
    policy_confirmed: bool
    sufficient_sample: bool
    lower_bound: float | None


@dataclass(frozen=True)
class Decision:
    status: Status
    reasons: tuple[Reason, ...]


def evaluate(request: Request) -> Decision:
    """Evaluate all applicable checks. See README.md for precedence and output order."""
    raise NotImplementedError("실습 08 · evaluate를 직접 구현해 주세요.")
