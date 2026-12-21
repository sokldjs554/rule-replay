"""Fixed-sample planning exercises. These synthetic scenarios never authorize release."""

from dataclasses import dataclass
from typing import Literal

from rule_replay.experiments.closure_inputs import ClosureCounts

Metric = Literal["error", "escape", "coverage"]
Status = Literal["within_budget", "over_budget", "out_of_range"]


@dataclass(frozen=True)
class Scenario:
    unsafe_allowed: int
    safe_held: int
    budget: int


@dataclass(frozen=True)
class Plan:
    minimum_allowed: int | None
    minimum_unsafe: int | None
    minimum_safe: int | None
    projected: ClosureCounts | None
    status: Status

    @property
    def total(self) -> int | None:
        if self.projected is None:
            return None
        c = self.projected
        return c.safe_allowed + c.safe_held + c.unsafe_allowed + c.unsafe_held


def examples() -> dict[str, Scenario]:
    """Hypotheses for a new study, never counts from a previous round."""
    return {
        "clean": Scenario(0, 0, 1000),
        "tight": Scenario(0, 0, 815),
        "one-error": Scenario(1, 0, 1500),
        "many-held": Scenario(0, 120, 1000),
        "mixed": Scenario(1, 150, 1400),
        "joint-limit": Scenario(36, 0, 10000),
        "out-of-range": Scenario(79, 0, 10000),
    }
