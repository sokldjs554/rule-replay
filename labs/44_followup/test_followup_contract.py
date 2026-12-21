"""Public examples of exact boundaries, sequential decisions and the original 5% checkpoints."""

from dataclasses import replace

import pytest
from followup import classify_window, plan_followup

from rule_replay.experiments.followup_inputs import (
    Arm,
    Plan,
    Reading,
    Study,
    checkpoints,
    simulate,
)

BASE = Arm(100, 1, 1000)
GOOD = Arm(40, 0, 1200)
SLOW = Arm(40, 0, 1501)
ERROR = Arm(40, 2, 1200)
HISTORY = tuple(Reading(i, BASE, GOOD) for i in range(1, 7))
POINTS = checkpoints()


@pytest.mark.parametrize(
    "baseline,candidate,critical,expected",
    [
        (BASE, GOOD, False, "steady"),
        (BASE, Arm(100, 3, 1500), False, "steady"),
        (BASE, Arm(100, 3, 1501), False, "latency"),
        (BASE, Arm(100, 4, 1500), False, "errors"),
        (BASE, Arm(100, 4, 1501), False, "both"),
        (Arm(1000, 80, 1001), Arm(50, 5, 1501), False, "steady"),
        (Arm(1000, 80, 1001), Arm(50, 5, 1502), False, "latency"),
        (Arm(100, 90, 2000), Arm(10, 1, 20), False, "steady"),
        (Arm(1, 0, 0), Arm(10, 0, 0), False, "steady"),
        (Arm(1, 0, 0), Arm(10, 0, 1), False, "latency"),
        (Arm(1, 0, 2), Arm(10**18, 2 * 10**16 + 1, 3), False, "errors"),
        (Arm(1, 0, 10**18), Arm(1, 0, 15 * 10**17 + 1), False, "latency"),
        (None, GOOD, False, "missing"),
        (BASE, None, False, "missing"),
        (None, None, False, "missing"),
        (None, None, True, "critical"),
        (BASE, SLOW, True, "critical"),
        (BASE, ERROR, True, "critical"),
    ],
)
def test_classification(baseline, candidate, critical, expected):
    assert classify_window(Reading(1, baseline, candidate, critical)) == expected


@pytest.mark.parametrize("bad", [None, True, 0, {}, [], BASE, "normal"])
@pytest.mark.parametrize("fn", [classify_window, plan_followup])
def test_wrong_input_type(fn, bad):
    with pytest.raises(ValueError):
        fn(bad)


@pytest.mark.parametrize("case", sorted(POINTS))
def test_checkpoint_agrees_with_saved_pre_action_state(case):
    point = POINTS[case]
    result = plan_followup(simulate(point))
    assert isinstance(result, Plan)
    assert (result.slot, result.windows) == (6, 6)
    assert result.candidates == sum(r.candidate.count for r in point.history)
    if point.original_ready:
        assert result.signal == "steady"
        assert result.action == {"normal": "recheck", "gap": "probe_gap"}[point.goal]
    else:
        assert (result.action, result.signal) == ("observe", "latency")


@pytest.mark.parametrize("case", ["normal-04", "normal-07", "normal-17", "gap-16"])
@pytest.mark.parametrize(
    "tail,signal,action",
    [
        ("slow", "latency", "rollback"),
        ("errors", "errors", "rollback"),
        ("steady", "steady", "ready"),
        ("critical", "critical", "rollback"),
        ("missing", "missing", "hold"),
    ],
)
def test_hypothetical_seventh_slot_never_changes_original(case, tail, signal, action):
    point = POINTS[case]
    study = simulate(point, tail)
    result = plan_followup(study)
    expected = action
    if action == "ready":
        expected = "recheck" if point.goal == "normal" else "probe_gap"
    assert (result.slot, result.signal, result.action) == (7, signal, expected)
    assert point.original_verdict == "incomplete"
    if tail in ("critical", "missing"):
        assert (result.windows, result.candidates) == (0, 0)
    else:
        assert (result.windows, result.candidates) == (
            7,
            sum(r.candidate.count for r in point.history) + 60,
        )


@pytest.mark.parametrize("count,action", [(39, "observe"), (40, "recheck"), (41, "recheck")])
def test_candidate_floor(count, action):
    history = tuple(Reading(i, BASE, Arm(32, 0, 1200)) for i in range(1, 6))
    study = Study("normal", history + (Reading(6, BASE, Arm(count, 0, 1200)),))
    assert plan_followup(study) == Plan(action, "steady", 6, 6, 160 + count)


@pytest.mark.parametrize("goal,expected", [("normal", "recheck"), ("gap", "probe_gap")])
def test_recovered_window_counts_previous_slow_samples(goal, expected):
    history = HISTORY[:4] + (Reading(5, BASE, SLOW), HISTORY[5])
    assert plan_followup(Study(goal, history, budget=0)) == Plan(expected, "steady", 6, 6, 240)


@pytest.mark.parametrize("goal,expected", [("normal", "recheck"), ("gap", "probe_gap")])
def test_no_lookahead_after_first_eligible_point(goal, expected):
    extra = (Reading(7, BASE, ERROR, True),)
    assert plan_followup(Study(goal, HISTORY, extra)) == Plan(expected, "steady", 6, 6, 240)


def test_stop_at_first_rollback_even_in_initial_history():
    history = (HISTORY[0], Reading(2, BASE, SLOW), Reading(3, BASE, ERROR), *HISTORY[3:])
    assert plan_followup(Study("normal", history)) == Plan("rollback", "errors", 3, 3, 120)


def test_missing_breaks_both_streaks():
    history = (
        *HISTORY[:3],
        Reading(4, BASE, SLOW),
        Reading(5, None, GOOD),
        Reading(6, BASE, ERROR),
    )
    assert plan_followup(Study("normal", history)) == Plan("observe", "errors", 6, 1, 40)


def test_wait_for_next_unobserved_slot_not_a_hypothetical_success():
    study = simulate(POINTS["normal-04"], "missing", 2)
    assert plan_followup(study) == Plan("observe", "missing", 7, 0, 0)


def test_budget_zero_never_consumes_extra():
    study = simulate(POINTS["normal-04"], "steady", 0)
    assert plan_followup(study) == Plan("hold", "latency", 6, 6, 372)


def test_six_fresh_slots_after_gap():
    study = simulate(POINTS["gap-16"], "rebuild", 7)
    assert plan_followup(replace(study, budget=6)) == Plan("hold", "steady", 12, 5, 300)
    assert plan_followup(study) == Plan("probe_gap", "steady", 13, 6, 360)


def test_two_slow_windows_at_budget_boundary():
    study = Study(
        "normal",
        HISTORY[:5] + (Reading(6, BASE, SLOW),),
        (Reading(7, BASE, SLOW), Reading(8, BASE, GOOD)),
        2,
    )
    assert plan_followup(study) == Plan("rollback", "latency", 7, 7, 280)


def test_critical_stops_before_six_even_without_samples():
    study = Study("normal", (Reading(1, None, None, True), *HISTORY[1:]))
    assert plan_followup(study) == Plan("rollback", "critical", 1, 0, 0)


def test_adequate_count_alone_does_not_allow_recheck():
    study = Study(
        "normal", (*HISTORY[:4], Reading(5, BASE, None), Reading(6, BASE, Arm(300, 0, 800)))
    )
    assert plan_followup(study) == Plan("observe", "steady", 6, 1, 300)


def test_no_observation_after_first_ready_extra():
    study = simulate(POINTS["normal-07"], "steady", 2)
    later = Reading(8, BASE, ERROR, True)
    assert plan_followup(replace(study, extra=study.extra + (later,))) == Plan(
        "recheck", "steady", 7, 7, 415
    )
