"""Fixed-size collection planning for hypothetical completion claims only."""

from typing import Annotated, Literal, Self

from pydantic import Field, model_validator

from rule_replay.experiments.closure_inputs import MAX_CASES
from rule_replay.experiments.collection import plan_collection
from rule_replay.experiments.collection_types import CollectionPlan, Quota, Study
from rule_replay.models import Contract

Count = Annotated[int, Field(strict=True, ge=0, le=MAX_CASES)]
Rate = Annotated[float, Field(strict=True, ge=0, le=1, allow_inf_nan=False)]


class QuotaRequest(Contract):
    safe: Count
    unsafe: Count


class CollectionRequest(Contract):
    quota: QuotaRequest
    low: Rate
    high: Rate
    target_pct: int = Field(strict=True, ge=1, le=99)
    budget: Count

    @model_validator(mode="after")
    def check_range(self) -> Self:
        if self.low > self.high:
            raise ValueError("위험 비율 하한이 상한을 초과합니다.")
        return self


class CollectionReport(Contract):
    source: Literal["synthetic"] = "synthetic"
    unit: Literal["eligible_completion_claim"] = "eligible_completion_claim"
    release_evidence: Literal[False] = False
    max_cases: int = MAX_CASES
    study: Study
    plan: CollectionPlan
    shortfall: int | None


def calculate(data: CollectionRequest) -> CollectionReport:
    study = Study(
        Quota(data.quota.safe, data.quota.unsafe),
        data.low,
        data.high,
        data.target_pct,
        data.budget,
    )
    plan = plan_collection(study)
    return CollectionReport(
        study=study,
        plan=plan,
        shortfall=None if plan.minimum is None else max(0, plan.minimum - study.budget),
    )
