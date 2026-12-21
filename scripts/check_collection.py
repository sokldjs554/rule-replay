"""Optional independent cross-check using SciPy PMFs and an exhaustive size scan."""

from itertools import product
from math import fsum, isclose

import numpy as np
from scipy import __version__
from scipy.stats import binom

from rule_replay.experiments.closure_inputs import MAX_CASES
from rule_replay.experiments.collection import collection_probability, plan_collection
from rule_replay.experiments.collection_types import TARGET_TOL, Quota, Study, studies


def check_probabilities():
    checks = 0
    rates = (0, 1e-18, 0.02, 0.25, 0.5, 0.8, 0.99, 1)
    for n, p in product((*range(13), 816, MAX_CASES), rates):
        masses = binom.pmf(np.arange(n + 1), n, p)
        counts = range(n + 2) if n < 13 else (0, 1, 408, n // 2, n - 1, n)
        for safe, unsafe in product(counts, repeat=2):
            end = max(0, n - safe + 1)
            reference = fsum(masses[unsafe:end])
            actual = collection_probability(n, Quota(safe, unsafe), p)
            if not isclose(actual, reference, abs_tol=1e-9):
                raise ValueError((n, p, safe, unsafe, actual, reference))
            checks += 1
    return checks


def check_plan(study):
    sizes = np.arange(MAX_CASES + 1)
    q = study.quota
    # Complement of the two disjoint failures at feasible sizes. Also probe interior rates.
    probabilities = []
    for p in np.linspace(study.low, study.high, 5):
        risk_miss = binom.cdf(q.unsafe - 1, sizes, p)
        safe_miss = binom.sf(sizes - q.safe, sizes, p)
        probabilities.append(np.where(sizes < q.safe + q.unsafe, 0, 1 - risk_miss - safe_miss))
    worst = np.min(probabilities, axis=0)
    eligible = np.flatnonzero(worst >= study.target_pct / 100 - TARGET_TOL)
    plan = plan_collection(study)
    n = int(eligible[0]) if eligible.size else None
    if n is None:
        absent = (q.safe and study.high == 1) or (q.unsafe and study.low == 0)
        status = "impossible" if absent else "out_of_range"
    else:
        status = "within_budget" if n <= study.budget else "over_budget"
    if (plan.minimum, plan.status) != (n, status):
        raise ValueError((study, plan, n, status))
    for idx, value in (
        (study.budget, plan.at_budget),
        (n, plan.at_minimum),
        (n - 1 if n else None, plan.previous),
    ):
        if idx is None:
            if value is not None:
                raise ValueError(plan)
        elif value is None or abs(value - worst[idx]) > 1e-9:
            raise ValueError((study, plan, idx, worst[idx]))


def main():
    print(f"SciPy {__version__} · {check_probabilities()} probability checks")
    plans = list(studies().values())
    for quota, interval, goal in product(
        (Quota(0, 0), Quota(0, 1), Quota(7, 0), Quota(4, 2), Quota(603, 602), Quota(9999, 2)),
        ((0, 0.1), (0.01, 0.2), (0.25, 0.75), (0.5, 0.5), (0.75, 1)),
        (50, 90, 99),
    ):
        plans.append(Study(quota, *interval, goal, 13))
    for study in plans:
        check_plan(study)
    print(f"{len(plans)} plans checked at every size from 0 to {MAX_CASES}")


if __name__ == "__main__":
    main()
