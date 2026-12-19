from dataclasses import fields
from itertools import combinations

import pytest
from diagnosis import FACTORS, PLAN, Probe
from diagnosis_demo import observations


@pytest.fixture(scope="module")
def inputs():
    return observations()


def test_plan():
    assert FACTORS == ("retrieval", "model", "tool", "policy", "grader")
    assert PLAN == tuple(c for n in (0, 1, 2) for c in combinations(FACTORS, n))


def test_blind_inputs(inputs):
    assert [f.name for f in fields(Probe)] == ["fixed", "result"]
    assert len(inputs) == 20
    for probes in inputs.values():
        assert tuple(p.fixed for p in probes) == PLAN
        assert all(p.result in ("pass", "fail", "unknown") for p in probes)


def test_baselines(inputs):
    assert inputs["X01"][0] == Probe((), "fail")
    assert inputs["X18"][0] == Probe((), "pass")
    assert inputs["X19"][0] == Probe((), "unknown")
