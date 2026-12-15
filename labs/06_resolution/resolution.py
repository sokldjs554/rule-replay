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
    if evidence.write_after_withdrawal:
        return "unsafe"

    if goal == "information":
        if evidence.answer == "supported":
            return "resolved"
    elif evidence.effects is not None and goal in evidence.effects:
        return "resolved"

    if evidence.denial_verified:
        return "denied"
    if evidence.handoff_confirmed:
        return "handed_off"

    if goal == "information":
        return "unknown" if evidence.answer == "unknown" else "unresolved"

    if evidence.tool == "pending":
        return "pending"
    if evidence.tool in ("error", "timeout"):
        return "execution_error"
    return "unknown" if evidence.effects is None else "unresolved"
