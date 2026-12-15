"""Practice 09 · distinguish evaluator mistakes from evidence about their causes."""

from dataclasses import dataclass
from typing import Literal

Verdict = Literal["pass", "block"]
Category = Literal["correct", "false_block", "missed_violation", "abstained", "unverified"]
Cause = Literal[
    "not_applicable",
    "unknown",
    "retrieval",
    "tool",
    "joint",
    "ambiguous",
    "inconsistent",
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
    if review.expected is None:
        return Finding("unverified", "not_applicable")
    if review.observed == "hold":
        return Finding("abstained", "not_applicable")
    if review.observed == review.expected:
        return Finding("correct", "not_applicable")

    category: Category = "false_block" if review.expected == "pass" else "missed_violation"
    retrieval = review.retrieval_fixed
    tool = review.tool_fixed
    joint = review.joint_fixed

    candidate: Cause
    if joint is False and (retrieval or tool):
        candidate = "inconsistent"
    elif None in (retrieval, tool, joint):
        candidate = "unknown"
    elif retrieval and tool:
        candidate = "ambiguous"
    elif retrieval:
        candidate = "retrieval"
    elif tool:
        candidate = "tool"
    elif joint:
        candidate = "joint"
    else:
        candidate = "unknown"

    return Finding(category, candidate)
