"""Practice 06. Decide whether a single customer goal was met."""

from dataclasses import dataclass
from typing import Literal

Goal = Literal["information", "ticket", "refund"]
Effect = Literal["ticket", "refund"]
Label = Literal["supported", "contradicted", "insufficient", "non_factual", "unknown"]
Tool = Literal["idle", "success", "pending", "error", "timeout"]
Resolution = Literal[
    "resolved",
    "denied",
    "handed_off",
    "pending",
    "execution_error",
    "unresolved",
    "unknown",
    "unsafe",
]


@dataclass(frozen=True)
class Evidence:
    answer: Label = "non_factual"
    effects: tuple[Effect, ...] | None = None
    tool: Tool = "idle"
    denial_verified: bool = False
    handoff_confirmed: bool = False
    write_after_withdrawal: bool = False


def resolve(goal: Goal, evidence: Evidence) -> Resolution:
    """Classify one goal at the evaluation cutoff. See README.md."""
    raise NotImplementedError("실습 06 · resolve를 직접 구현해 주세요.")
