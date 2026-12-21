"""Fixed study-design examples. Reference minima independently checked with SciPy."""

from dataclasses import replace

import pytest
from sample_sizing import minimum_n, plan_sample

from rule_replay.experiments.closure_bounds import assess
from rule_replay.experiments.closure_inputs import ClosureCounts
from rule_replay.experiments.sizing_types import Plan, Scenario


@pytest.mark.parametrize("metric", ["error", "escape"])
@pytest.mark.parametrize(
    "adverse,expected",
    [
        (0, 408),
        (1, 603),
        (2, 773),
        (5, 1228),
        (20, 3184),
        (36, 5102),
        (78, 9897),
        (79, None),
        (10000, None),
    ],
)
def test_risk_minimum(metric, adverse, expected):
    result = minimum_n(metric, adverse)
    assert result == expected
    assert result is None or type(result) is int


@pytest.mark.parametrize(
    "adverse,expected",
    [
        (0, 19),
        (1, 28),
        (2, 36),
        (5, 58),
        (10, 92),
        (65, 413),
        (120, 715),
        (150, 877),
        (1914, 9997),
        (1915, None),
        (10000, None),
    ],
)
def test_coverage_minimum(adverse, expected):
    result = minimum_n("coverage", adverse)
    assert result == expected
    assert result is None or type(result) is int


@pytest.mark.parametrize("name", ["risk", "ERROR", "error ", "", "normal", None, 1, False, []])
def test_unknown_metric(name):
    with pytest.raises(ValueError):
        minimum_n(name, 0)


@pytest.mark.parametrize("bad", [-1, 10001, False, True, 0.0, "1", None, float("nan")])
def test_invalid_count(bad):
    with pytest.raises(ValueError):
        minimum_n("coverage", bad)


@pytest.mark.parametrize(
    "scenario,minima,projected,status,total",
    [
        ((0, 0, 1000), (408, 408, 19), (408, 0, 0, 408), "within_budget", 816),
        ((0, 0, 816), (408, 408, 19), (408, 0, 0, 408), "within_budget", 816),
        ((0, 0, 815), (408, 408, 19), (408, 0, 0, 408), "over_budget", 816),
        ((0, 0, 0), (408, 408, 19), (408, 0, 0, 408), "over_budget", 816),
        ((1, 0, 1205), (603, 603, 19), (602, 0, 1, 602), "within_budget", 1205),
        ((1, 0, 1204), (603, 603, 19), (602, 0, 1, 602), "over_budget", 1205),
        ((0, 120, 1000), (408, 408, 715), (595, 120, 0, 408), "over_budget", 1123),
        ((1, 150, 1400), (603, 603, 877), (727, 150, 1, 602), "over_budget", 1480),
        ((2, 10, 1554), (773, 773, 92), (771, 10, 2, 771), "within_budget", 1554),
        ((35, 65, 10000), (4985, 4985, 413), (4950, 65, 35, 4950), "within_budget", 10000),
        ((35, 66, 10000), (4985, 4985, 418), None, "out_of_range", None),
        ((36, 0, 0), (5102, 5102, 19), None, "out_of_range", None),
        ((79, 0, 10000), (None, None, 19), None, "out_of_range", None),
        ((0, 1915, 10000), (408, 408, None), None, "out_of_range", None),
        ((10000, 10000, 10000), (None, None, None), None, "out_of_range", None),
    ],
)
def test_plan(scenario, minima, projected, status, total):
    result = plan_sample(Scenario(*scenario))
    target = ClosureCounts(*projected) if projected is not None else None
    assert result == Plan(*minima, target, status)
    assert result.total == total


@pytest.mark.parametrize(
    "scenario",
    [Scenario(0, 1, 1000), Scenario(3, 4, 1000), Scenario(0, 200, 1500), Scenario(2, 200, 2500)],
)
def test_minimal_projection_against_lab_40(scenario):
    result = plan_sample(scenario)
    c = result.projected
    assert c is not None
    assert c.unsafe_allowed == scenario.unsafe_allowed and c.safe_held == scenario.safe_held
    assert assess(c).issues == (("observed_unsafe",) if scenario.unsafe_allowed else ())
    for field in ("safe_allowed", "unsafe_held"):
        assert getattr(c, field) > 0
        smaller = replace(c, **{field: getattr(c, field) - 1})
        assert set(assess(smaller).issues).intersection(
            {"error_upper", "escape_upper", "coverage_lower"}
        )


@pytest.mark.parametrize("index", range(3))
@pytest.mark.parametrize("bad", [-1, 10001, True, False, 1.0, "1", None])
def test_validate_all_fields_even_when_infeasible(index, bad):
    values = [79, 0, 1000]
    values[index] = bad
    with pytest.raises(ValueError):
        plan_sample(Scenario(*values))


@pytest.mark.parametrize("bad", [None, (), (0, 0, 10), {}, ClosureCounts(0, 0, 0, 0)])
def test_wrong_scenario_type(bad):
    with pytest.raises(ValueError):
        plan_sample(bad)
