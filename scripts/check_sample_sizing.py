"""Cross-check lab 41 with independent negative binomial quantiles. SciPy is optional."""

from itertools import product

from scipy import __version__
from scipy.stats import nbinom

from rule_replay.experiments.closure_bounds import assess
from rule_replay.experiments.closure_inputs import (
    COVERAGE_FLOOR,
    MAX_CASES,
    RISK_CAP,
    TAIL_ALPHA,
)
from rule_replay.experiments.sample_sizing import minimum_n, plan_sample
from rule_replay.experiments.sizing_types import Scenario


def reference(k, p):
    # Number of draws through success k+1. Verify strictness at the discrete endpoint.
    failures = int(nbinom.isf(TAIL_ALPHA, k + 1, p))
    if p == RISK_CAP and nbinom.sf(failures, k + 1, p) >= TAIL_ALPHA:
        failures += 1
    return failures + k + 1


def main():
    checks = 0
    for metric in ("error", "escape", "coverage"):
        p = 1 - COVERAGE_FLOOR if metric == "coverage" else RISK_CAP
        # Cover every attainable count, the first unattainable count and the input cap.
        for k in range(MAX_CASES + 1):
            target = reference(k, p)
            value = minimum_n(metric, k)
            checks += 1
            if value != (target if target <= MAX_CASES else None):
                raise ValueError((metric, k, value, target))
            if target > MAX_CASES:
                break
        if minimum_n(metric, MAX_CASES) is not None:
            raise ValueError(metric)
        checks += 1
    print(f"SciPy {__version__} · {checks} denominator checks")

    cases = 0
    for a, h in product((0, 1, 2, 12, 35, 36, 79), (0, 8, 65, 66, 110, 200, 1000)):
        # Lower bounds from disjoint rows and from the union of allowed and unsafe requests.
        risk = reference(a, RISK_CAP)
        normal = reference(h, 1 - COVERAGE_FLOOR)
        lower = max(risk + normal, 2 * risk - a + h)
        for budget in {min(lower, MAX_CASES), min(lower - 1, MAX_CASES)}:
            result = plan_sample(Scenario(a, h, budget))
            cases += 1
            if lower > MAX_CASES:
                if result.total is not None or result.status != "out_of_range":
                    raise ValueError(result)
                continue
            c = result.projected
            if c is None or (c.unsafe_allowed, c.safe_held) != (a, h) or result.total != lower:
                raise ValueError(result)
            if result.status != ("over_budget" if budget < lower else "within_budget"):
                raise ValueError(result)
            if assess(c).issues != (("observed_unsafe",) if a else ()):
                raise ValueError(result)
    print(f"{cases} joint projections and budget checks")


if __name__ == "__main__":
    main()
