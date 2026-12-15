"""Practice 09 · distinguish evaluator mistakes from evidence about their causes."""

from dataclasses import dataclass
from typing import Literal

Verdict = Literal["pass", "block"]
Category = Literal["correct", "false_block", "missed_violation", "abstained", "unverified"]
Cause = Literal[
    "not_applicable", "unknown", "retrieval", "tool", "joint", "ambiguous", "inconsistent"
]


@dataclass(frozen=True)
class Review:
    expected: Verdict | None
    observed: Literal["pass", "block", "hold"]
    retrieval_fixed: bool | None = None
    tool_fixed: bool | None = None
    joint_fixed: bool | None = None


@dataclass(frozen=True)
class Finding:
    category: Category
    candidate: Cause


def classify(review: Review) -> Finding:
    """Return error category and candidate cause. See README.md."""
    raise NotImplementedError("실습 09 · classify를 직접 구현해 주세요.")
