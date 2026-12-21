"""Lab 39. Event-level consent evidence and an immutable before/after audit record."""

from dataclasses import dataclass
from typing import Literal

from rule_replay.experiments.guard_types import GuardDecision

UseStatus = Literal["authorized", "no_grant", "withdrawn", "revision_mismatch", "deleted"]


@dataclass(frozen=True)
class UseTrace:
    seq: int
    status: UseStatus
    basis_seq: int | None


@dataclass(frozen=True)
class Recheck:
    before: GuardDecision
    after: GuardDecision
    traces: tuple[UseTrace, ...] = ()
