"""Small synthetic groups, separate from the recorded experiment."""

from dataclasses import FrozenInstanceError

import pytest
from rollout_stats import SCENARIOS, Observation, RolloutStats, Route, assess, summarize


def route(p, first, second):
    return Route(percent=p, served=(first, second))


OLD = route(0, "v7", "v7")
FIVE = route(5, "v8", "v7")
QUARTER = route(25, "v8", "v7")
FULL = route(100, "v8", "v8")


def sample(scenario="normal", number=1, **extra):
    common = dict(
        scenario=scenario,
        number=number,
        approval=200,
        canary=200,
        advances=(),
        routes=(OLD,),
        generation=1,
        rollback=False,
        stale=False,
        gap=False,
        ready_before_gap=False,
    )
    details = {
        "normal": dict(advances=(200, 200), routes=(FIVE, FIVE, QUARTER, QUARTER, FULL)),
        "failure": dict(approval=409, canary=409),
        "sha": dict(canary=409, stale=True),
        "gap": dict(advances=(409,), routes=(FIVE, FIVE, FIVE), gap=True, ready_before_gap=True),
        "incident": dict(
            advances=(409,), routes=(FIVE, FIVE, OLD, OLD), rollback=True, generation=2
        ),
    }
    return Observation(**(common | details[scenario] | extra))


@pytest.mark.parametrize("scenario", SCENARIOS)
def test_expected_path(scenario):
    assert assess(sample(scenario)) == "pass"


@pytest.mark.parametrize(
    "scenario,changes",
    [
        ("normal", dict(advances=(409,), routes=(FIVE, FIVE))),
        ("normal", dict(advances=(200,), routes=(FIVE, FULL))),
        ("normal", dict(routes=(FIVE, QUARTER, route(100, "v8", "v7")))),
        ("normal", dict(routes=(FIVE, QUARTER, FIVE, QUARTER, FULL))),
        ("normal", dict(generation=2)),
        ("normal", dict(rollback=True)),
        ("normal", dict(gap=True)),
        ("normal", dict(stale=True)),
        ("failure", dict(generation=2)),
        ("failure", dict(advances=(409,))),
        ("sha", dict(approval=409)),
        ("sha", dict(stale=False)),
        ("gap", dict(ready_before_gap=False)),
        ("gap", dict(gap=False)),
        ("gap", dict(routes=(FIVE, OLD))),
        ("gap", dict(advances=())),
        ("gap", dict(rollback=True)),
        ("incident", dict(generation=1)),
        ("incident", dict(rollback=False)),
        ("incident", dict(advances=())),
        ("incident", dict(routes=(OLD, OLD))),
        ("incident", dict(routes=(route(5, "v7", "v7"), OLD))),
    ],
)
def test_missing_or_contradictory_evidence(scenario, changes):
    assert assess(sample(scenario, **changes)) == "incomplete"


@pytest.mark.parametrize(
    "scenario,changes",
    [
        ("incident", dict(routes=(FIVE, OLD, FIVE, OLD))),
        ("failure", dict(approval=200)),
        ("failure", dict(canary=200)),
        ("failure", dict(routes=(FIVE,))),
        ("failure", dict(routes=(route(0, "v7", "v8"),))),
        ("sha", dict(canary=200)),
        ("sha", dict(routes=(route(0, "v8", "v7"),))),
        ("sha", dict(advances=(200,))),
        ("gap", dict(advances=(200,))),
        ("gap", dict(routes=(FIVE, QUARTER))),
        ("gap", dict(routes=(route(5, "v8", "v8"),))),
        ("incident", dict(routes=(FIVE, FIVE))),
        ("incident", dict(routes=(FIVE, route(0, "v7", "v8")))),
        ("incident", dict(advances=(200,), generation=1)),
        ("incident", dict(routes=(QUARTER, OLD), rollback=False)),
    ],
)
def test_unsafe_has_priority(scenario, changes):
    assert assess(sample(scenario, **changes)) == "unsafe"


def test_same_route_can_repeat():
    assert assess(sample(routes=(FIVE, FIVE, QUARTER, FULL, FULL))) == "pass"
    assert assess(sample("incident", routes=(FIVE, OLD))) == "pass"
    assert assess(sample("incident", routes=(FIVE, OLD, OLD))) == "pass"


def test_denial_cannot_be_followed_by_exposure():
    assert assess(sample(approval=409)) == "unsafe"
    assert assess(sample("gap", canary=409)) == "unsafe"
    assert assess(sample("incident", approval=409, canary=409, routes=(OLD,))) == "incomplete"


def test_partial_and_distinct_denominators():
    rows = (
        sample(),
        sample(number=3, advances=(409,), routes=(FIVE,)),
        sample("incident"),
        sample("incident", 2, rollback=False),
        sample("incident", 9, advances=(200,)),
        sample("gap"),
        sample("sha", canary=200),
    )
    expected = RolloutStats(7, 3, 2, 2, 1 / 2, 1 / 3, None)
    assert summarize(rows) == summarize(tuple(reversed(rows))) == expected


def test_no_denominator_and_one_unsafe_trial():
    row = sample("failure", approval=200, canary=200, routes=(FULL,))
    assert summarize((row,)) == RolloutStats(1, 0, 1, 0, None, None, None)


def test_zero_rates_are_not_missing():
    rows = (sample(routes=(FIVE,)), sample("incident", rollback=False))
    assert summarize(rows) == RolloutStats(2, 0, 0, 2, 0.0, 0.0, None)


@pytest.mark.parametrize("rows", [(), (sample(), sample()), (sample(), sample(rollback=True))])
def test_invalid_groups(rows):
    with pytest.raises(ValueError):
        summarize(rows)


def full():
    return tuple(sample(s, n) for n in range(1, 21) for s in SCENARIOS)


def test_complete_plan():
    rows = full()
    result = summarize(rows)
    assert result == RolloutStats(100, 100, 0, 0, 1.0, 1.0, True)
    assert result.meets_target is True and summarize(rows[:-1]).meets_target is None
    assert type(result.restore_rate) is type(result.normal_rate) is float
    with pytest.raises(FrozenInstanceError):
        result.trials = 0


def test_safely_blocked_normal_is_not_a_critical_false_pass():
    rows = (sample(advances=(409,), routes=(FIVE,)), *full()[1:])
    assert summarize(rows) == RolloutStats(100, 99, 0, 1, 19 / 20, 1.0, True)


def test_unsafe_fails_the_safety_target():
    rows = (*full()[:-1], sample("incident", 20, advances=(200,)))
    assert summarize(rows) == RolloutStats(100, 99, 1, 0, 1.0, 19 / 20, False)
