"""Bound hypothetical token charges on the fixed return cases. No provider or ledger I/O."""

from typing import Annotated, Literal

from pydantic import Field, StrictInt, field_validator

from rule_replay.experiments.benchmark import inputs
from rule_replay.models import Contract

Tokens = Annotated[StrictInt, Field(ge=1, le=1_000_000)]
Price = Annotated[StrictInt, Field(ge=0, le=1_000_000)]


class Rates(Contract):
    """Integer nanodollars per token, equivalent to millidollars per million tokens."""

    input_nusd: Price
    output_nusd: Price


class Plan(Contract):
    repeats: StrictInt
    calls_per_run: StrictInt = Field(ge=1, le=4)
    retries: StrictInt = Field(ge=0, le=3)
    input_tokens: Tokens
    output_tokens: Tokens
    baseline: Rates
    candidate: Rates

    @field_validator("repeats")
    @classmethod
    def validate_repeats(cls, value: int) -> int:
        if value not in (3, 5):
            raise ValueError("반복은 3회 또는 5회입니다.")
        return value


class Quote(Contract):
    mode: Literal["estimate-only"] = "estimate-only"
    source: str
    cases: int
    base_calls: int
    max_calls: int
    base_microusd: int
    max_microusd: int
    baseline_microusd: int
    candidate_microusd: int


def estimate(plan: Plan) -> Quote:
    cases, _, source = inputs()
    calls = len(cases) * plan.repeats * plan.calls_per_run
    maximum = calls * (1 + plan.retries)

    def subtotal(rates: Rates, attempts: int) -> int:
        per_call = plan.input_tokens * rates.input_nusd + plan.output_tokens * rates.output_nusd
        # Round only the final amount for each separately reservable arm.
        return (per_call * attempts + 999) // 1000

    baseline = subtotal(plan.baseline, maximum)
    candidate = subtotal(plan.candidate, maximum)
    return Quote(
        source=source,
        cases=len(cases),
        base_calls=2 * calls,
        max_calls=2 * maximum,
        base_microusd=subtotal(plan.baseline, calls) + subtotal(plan.candidate, calls),
        max_microusd=baseline + candidate,
        baseline_microusd=baseline,
        candidate_microusd=candidate,
    )
