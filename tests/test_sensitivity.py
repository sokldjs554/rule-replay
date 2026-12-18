"""Small exhaustive oracle independent of the linear-time algorithm."""

from itertools import product

import pytest

from rule_replay.experiments.sensitivity import Effect, Sensitivity, analyze_sensitivity


@pytest.mark.parametrize("size", [1, 2, 3])
def test_all_review_tables_against_enumeration(size):
    triples = tuple(product((-1, 0, 1), repeat=3))
    for table in product(triples, repeat=size):
        rows = tuple(Effect(str(i), *values) for i, values in enumerate(table))
        final = tuple(r.final for r in rows)
        gap = sum(final)
        totals, costs = [], []
        for choice in product(*table):
            score = sum(choice)
            totals.append(score)
            if score * gap <= 0:
                costs.append(sum(v != w for v, w in zip(final, choice, strict=True)))
        assert analyze_sensitivity(rows) == Sensitivity(
            size, gap / size, min(totals) / size, max(totals) / size, min(costs, default=None)
        )
