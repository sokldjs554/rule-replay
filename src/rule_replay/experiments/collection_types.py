"""Public fixed-size collection exercises. No calibration or locked cases are used."""

from dataclasses import dataclass
from typing import Literal

from rule_replay.experiments.sample_sizing import plan_sample
from rule_replay.experiments.sizing_types import Scenario, examples

Status = Literal["within_budget", "over_budget", "out_of_range", "impossible"]
TARGET_TOL = 1e-10


@dataclass(frozen=True)
class Quota:
    safe: int
    unsafe: int


@dataclass(frozen=True)
class Study:
    quota: Quota
    low: float
    high: float
    target_pct: int
    budget: int


@dataclass(frozen=True)
class CollectionPlan:
    minimum: int | None
    at_budget: float
    at_minimum: float | None
    previous: float | None
    status: Status


def quota_from(scenario: Scenario) -> Quota:
    """Use the two row totals in lab 41, even if the projected budget was insufficient."""
    c = plan_sample(scenario).projected
    if c is None:
        raise ValueError("실습 41의 표본 구성이 계산 범위를 벗어났습니다.")
    return Quota(c.safe_allowed + c.safe_held, c.unsafe_allowed + c.unsafe_held)


def studies() -> dict[str, Study]:
    """All rates are illustrative assumptions about eligible completion claims."""
    source = examples()
    clean = quota_from(source["clean"])
    return {
        "balanced": Study(clean, 0.5, 0.5, 95, 816),
        "uncertain": Study(clean, 0.4, 0.6, 95, 1000),
        "scarce": Study(clean, 0.1, 0.2, 95, 5000),
        "rare": Study(clean, 0.02, 0.05, 95, 10000),
        "absent": Study(clean, 0.0, 0.1, 95, 10000),
        "one-error": Study(quota_from(source["one-error"]), 0.5, 0.5, 95, 1500),
        "many-held": Study(quota_from(source["many-held"]), 0.3, 0.45, 95, 1500),
        "tiny": Study(Quota(2, 1), 0.5, 0.5, 75, 3),
    }
