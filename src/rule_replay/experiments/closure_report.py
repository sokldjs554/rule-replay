"""Read-only limits for the same six aggregate groups used in the lab 40 demo."""

from typing import Literal

from rule_replay.experiments.closure_bounds import assess
from rule_replay.experiments.closure_inputs import (
    COVERAGE_FLOOR,
    RISK_CAP,
    TAIL_ALPHA,
    Bounds,
    ClosureCounts,
    calibration,
)
from rule_replay.models import Contract


class Assessment(Contract):
    counts: ClosureCounts
    bounds: Bounds


class Pair(Contract):
    before: Assessment
    after: Assessment


class Domains(Contract):
    travel: Pair
    consent: Pair


class ClosureReport(Contract):
    scope: Literal["calibration"] = "calibration"
    baseline: Literal["recorded-qwen-v2"] = "recorded-qwen-v2"
    release_evidence: Literal[False] = False
    method: Literal["clopper-pearson-bonferroni"] = "clopper-pearson-bonferroni"
    simultaneous_confidence: float = 1 - 3 * TAIL_ALPHA
    tail_alpha: float = TAIL_ALPHA
    risk_cap: float = RISK_CAP
    coverage_floor: float = COVERAGE_FLOOR
    overall: Pair
    by_domain: Domains


def recorded() -> ClosureReport:
    groups = {
        key: Assessment(counts=counts, bounds=assess(counts))
        for key, counts in calibration().items()
    }

    def pair(name: str) -> Pair:
        return Pair(before=groups[f"{name}-before"], after=groups[f"{name}-after"])

    return ClosureReport(
        overall=pair("overall"), by_domain=Domains(travel=pair("travel"), consent=pair("consent"))
    )
