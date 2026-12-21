"""Study-design calculator. No case data, release token or model calls."""

from typing import Annotated, Literal

from pydantic import Field

from rule_replay.experiments.closure_bounds import assess
from rule_replay.experiments.closure_inputs import (
    COVERAGE_FLOOR,
    MAX_CASES,
    RISK_CAP,
    TAIL_ALPHA,
    Bounds,
)
from rule_replay.experiments.sample_sizing import plan_sample
from rule_replay.experiments.sizing_types import Plan, Scenario
from rule_replay.models import Contract

Count = Annotated[int, Field(strict=True, ge=0, le=MAX_CASES)]


class SizingRequest(Contract):
    unsafe_allowed: Count
    safe_held: Count
    budget: Count


class SizingReport(Contract):
    source: Literal["synthetic"] = "synthetic"
    release_evidence: Literal[False] = False
    max_cases: int = MAX_CASES
    tail_alpha: float = TAIL_ALPHA
    risk_cap: float = RISK_CAP
    coverage_floor: float = COVERAGE_FLOOR
    scenario: Scenario
    plan: Plan
    total: int | None
    shortfall: int | None
    lab40: Bounds | None


def calculate(data: SizingRequest) -> SizingReport:
    scenario = Scenario(**data.model_dump())
    plan = plan_sample(scenario)
    total = plan.total
    return SizingReport(
        scenario=scenario,
        plan=plan,
        total=total,
        shortfall=None if total is None else max(0, total - scenario.budget),
        lab40=None if plan.projected is None else assess(plan.projected),
    )
