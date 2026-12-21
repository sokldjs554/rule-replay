"""Fixed distribution and boundary examples. No reference solver or SciPy dependency."""

import pytest
from collection import collection_probability, plan_collection

from rule_replay.experiments.collection_types import CollectionPlan, Quota, Study, studies

TOL = 1e-9


def check_probability(value, expected):
    assert type(value) in (int, float) and 0 <= value <= 1
    assert value == pytest.approx(expected, abs=TOL)


@pytest.mark.parametrize(
    "n,safe,unsafe,rate,expected",
    [
        (0, 0, 0, 0.4, 1),
        (0, 1, 0, 0, 0),
        (0, 0, 1, 1, 0),
        (4, 2, 3, 0.5, 0),
        (5, 0, 0, 0.31, 1),
        (1, 0, 1, 0.2, 0.2),
        (1, 1, 0, 0.2, 0.8),
        (3, 2, 1, 0.5, 0.375),
        (4, 2, 1, 0.5, 0.625),
        (5, 2, 1, 0.25, 0.7470703125),
        (9, 9, 0, 0, 1),
        (9, 8, 1, 0, 0),
        (9, 0, 9, 1, 1),
        (9, 1, 0, 1, 0),
        (8, 0, 3, 0.4, 0.68460544),
        (13, 4, 2, 0.6, 0.8312827281408),
        (20, 3, 2, 0.25, 0.9756873735241242),
        (20, 3, 2, 0.8, 0.7939152810506764),
        (815, 408, 408, 0.5, 0),
        (816, 408, 408, 0.5, 0.027922990349937),
        (1000, 408, 408, 0.4, 0.313575943809513),
        (4400, 408, 408, 0.1, 0.9499990004379),
        (10000, 5000, 5000, 0.5, 0.0079786461393834),
        (10000, 10000, 10000, 0.5, 0),
        (10000, 408, 408, 0.5, 1),
    ],
)
def test_joint_probability(n, safe, unsafe, rate, expected):
    check_probability(collection_probability(n, Quota(safe, unsafe), rate), expected)


@pytest.mark.parametrize("n", [-1, 10001, False, True, 0.0, None, "5"])
def test_invalid_size_even_with_no_requirements(n):
    with pytest.raises(ValueError):
        collection_probability(n, Quota(0, 0), 0.5)


@pytest.mark.parametrize(
    "quota",
    [
        None,
        (0, 0),
        {},
        Quota(0, -1),
        Quota(-1, 0),
        Quota(True, 0),
        Quota(0, False),
        Quota(1.0, 1),
        Quota(0, "0"),
        Quota(0, 10001),
        Quota(10001, 1),
    ],
)
def test_bad_quota_rejected_by_both_functions(quota):
    with pytest.raises(ValueError):
        collection_probability(0, quota, 0.5)
    with pytest.raises(ValueError):
        plan_collection(Study(quota, 0.1, 0.2, 95, 100))


@pytest.mark.parametrize(
    "rate", [-0.01, 1.01, True, False, None, "0.5", float("nan"), float("inf")]
)
def test_invalid_rate_even_if_budget_impossible(rate):
    with pytest.raises(ValueError):
        collection_probability(1, Quota(2, 1), rate)


def check_plan(result, minimum, at_budget, at_minimum, previous, status):
    assert isinstance(result, CollectionPlan)
    assert result.status == status
    assert result.minimum == minimum
    assert result.minimum is None or type(result.minimum) is int
    check_probability(result.at_budget, at_budget)
    for value, expected in ((result.at_minimum, at_minimum), (result.previous, previous)):
        if expected is None:
            assert value is None
        else:
            check_probability(value, expected)


@pytest.mark.parametrize(
    "name,minimum,at_budget,at_minimum,previous,status",
    [
        ("balanced", 873, 0.027922990349937, 0.95041629472625, 0.94648812384289, "over_budget"),
        ("uncertain", 1085, 0.31357594380951, 0.95011423892788, 0.94757100798431, "over_budget"),
        ("scarce", 4401, 0.99999633942617, 0.95050733115514, 0.9499990004379, "within_budget"),
        ("rare", None, 4.218070802e-39, None, None, "out_of_range"),
        ("absent", None, 0, None, None, "impossible"),
        ("one-error", 1274, 0.99999999999998, 0.95009258962252, 0.94682427470026, "within_budget"),
        ("many-held", 1454, 0.9921003903892, 0.95044929990064, 0.94870237597172, "within_budget"),
        ("tiny", 5, 0.375, 0.78125, 0.625, "over_budget"),
    ],
)
def test_scenarios(name, minimum, at_budget, at_minimum, previous, status):
    check_plan(plan_collection(studies()[name]), minimum, at_budget, at_minimum, previous, status)


@pytest.mark.parametrize(
    "args,minimum,at_budget,at_minimum,previous,status",
    [
        ((0, 0, 0, 1, 90, 0), 0, 1, 1, None, "within_budget"),
        ((0, 1, 0.5, 0.8, 50, 0), 1, 0, 0.5, 0, "over_budget"),
        ((1, 0, 0.3, 0.5, 75, 1), 2, 0.5, 0.75, 0.5, "over_budget"),
        ((1, 1, 0.5, 0.5, 50, 2), 2, 0.5, 0.5, 0, "within_budget"),
        (
            (3, 2, 0.25, 0.8, 90, 20),
            25,
            0.79391528105068,
            0.90177477715631,
            0.88548261279041,
            "over_budget",
        ),
        (
            (3, 1, 0.1, 0.25, 95, 30),
            29,
            0.95760884172478,
            0.95289871302754,
            0.94766523669726,
            "within_budget",
        ),
        (
            (4, 2, 0.35, 0.55, 95, 10),
            15,
            0.7294598051458,
            0.95745725388211,
            0.93653170475757,
            "over_budget",
        ),
        (
            (408, 408, 0.5, 0.5, 99, 900),
            892,
            0.99542005339455,
            0.9901060629202,
            0.9891472485737,
            "within_budget",
        ),
        ((0, 10000, 1, 1, 99, 9999), 10000, 0, 1, 0, "over_budget"),
        ((10000, 0, 0, 0, 99, 10000), 10000, 1, 1, 0, "within_budget"),
        ((5000, 5000, 0.5, 0.5, 50, 10000), None, 0.0079786461393834, None, None, "out_of_range"),
        ((10000, 1, 0.1, 0.9, 95, 10000), None, 0, None, None, "out_of_range"),
        ((1, 0, 0.5, 1, 90, 20), None, 0, None, None, "impossible"),
        ((0, 1, 0, 1, 90, 20), None, 0, None, None, "impossible"),
        ((10000, 1, 0, 1, 95, 0), None, 0, None, None, "impossible"),
    ],
)
def test_interval_and_limits(args, minimum, at_budget, at_minimum, previous, status):
    safe, unsafe, low, high, target, budget = args
    study = Study(Quota(safe, unsafe), low, high, target, budget)
    check_plan(plan_collection(study), minimum, at_budget, at_minimum, previous, status)


@pytest.mark.parametrize(
    "low,high",
    [
        (-0.1, 0.5),
        (0.5, 1.1),
        (0.6, 0.4),
        (0, float("nan")),
        (float("nan"), 1),
        (None, 1),
        (0, "1"),
        (False, 1),
        (0, True),
        (0, float("inf")),
    ],
)
def test_invalid_interval(low, high):
    with pytest.raises(ValueError):
        plan_collection(Study(Quota(0, 0), low, high, 95, 0))


@pytest.mark.parametrize("target", [0, 100, -1, True, 0.95, 95.0, None, "95"])
def test_invalid_goal_before_impossible(target):
    with pytest.raises(ValueError):
        plan_collection(Study(Quota(1, 1), 0, 1, target, 0))


@pytest.mark.parametrize("budget", [-1, 10001, True, False, 0.0, None, "1000"])
def test_invalid_budget_even_if_no_solution(budget):
    with pytest.raises(ValueError):
        plan_collection(Study(Quota(10000, 10000), 0.5, 0.5, 95, budget))


@pytest.mark.parametrize("bad", [None, {}, Quota(1, 2), (Quota(1, 2), 0, 1, 95, 0)])
def test_not_study(bad):
    with pytest.raises(ValueError):
        plan_collection(bad)
