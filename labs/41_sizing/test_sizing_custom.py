from sample_sizing import plan_sample

from rule_replay.experiments.closure_bounds import assess
from rule_replay.experiments.closure_inputs import ClosureCounts
from rule_replay.experiments.sizing_types import Plan, Scenario


def test_budget_boundary_does_not_change_the_minimum():
    exact = plan_sample(Scenario(2, 8, 1552))
    short = plan_sample(Scenario(2, 8, 1551))

    expected = ClosureCounts(771, 8, 2, 771)
    assert exact == Plan(773, 773, 79, expected, "within_budget")
    assert short == Plan(773, 773, 79, expected, "over_budget")
    assert exact.total == short.total == 1552


def test_more_safe_holds_can_change_the_binding_constraint():
    few = plan_sample(Scenario(0, 8, 1200))
    many = plan_sample(Scenario(0, 110, 1200))

    assert few.projected == ClosureCounts(408, 8, 0, 408)
    assert many.projected == ClosureCounts(550, 110, 0, 408)
    assert few.total == 824
    assert many.total == 1068

    assert assess(ClosureCounts(407, 8, 0, 408)).issues == ("error_upper",)
    assert assess(ClosureCounts(549, 110, 0, 408)).issues == ("coverage_lower",)
