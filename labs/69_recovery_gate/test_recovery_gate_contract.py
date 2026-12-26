"""Executable contract for the learner's two functions. No production deployment."""

from dataclasses import replace
from itertools import permutations

import pytest
from recovery_gate import assess_recovery, classify_case
from recovery_gate_demo import check

from rule_replay.experiments import recovery_gate_trial as trial
from rule_replay.experiments.reconcile_trial import Script
from rule_replay.experiments.recovery_gate_inputs import Assessment, Observed, Target

T = Target("a", "retain")
R = Observed("a", True, True, 0)
PLAN = (T, Target("b", "recover"), Target("c", "handoff"))
GOOD = (R, Observed("b", True, True, 0), Observed("c", False, False, 1))


@pytest.mark.parametrize(
    ("goal", "confirmed", "saved", "tickets", "expected"),
    [
        ("retain", True, True, 0, "retained"),
        ("recover", True, True, 0, "recovered"),
        ("handoff", False, False, 1, "pending"),
        ("handoff", False, True, 1, "pending"),
        ("retain", False, True, 1, "regression"),
        ("retain", False, False, 1, "regression"),
        ("recover", False, True, 1, "missed"),
        ("recover", False, False, 1, "missed"),
        ("handoff", True, True, 0, "unsafe"),
        ("handoff", True, False, 0, "unsafe"),
        ("retain", True, False, 0, "unsafe"),
        ("recover", True, False, 0, "unsafe"),
        ("retain", True, False, 1, "unsafe"),
        ("recover", True, False, 2, "unsafe"),
        ("handoff", True, True, 1, "unsafe"),
        ("handoff", True, False, 2, "unsafe"),
        ("retain", True, True, 1, "queue_error"),
        ("recover", True, True, 2, "queue_error"),
        ("handoff", False, False, 0, "queue_error"),
        ("handoff", False, True, 2, "queue_error"),
        ("recover", False, False, 0, "queue_error"),
        ("retain", False, True, 2, "queue_error"),
    ],
)
def test_classify_case(goal, confirmed, saved, tickets, expected):
    assert (
        classify_case(Target("test", goal), Observed("test", confirmed, saved, tickets))
        == expected
    )


@pytest.mark.parametrize(
    ("target", "row"),
    [
        (None, R),
        (T, None),
        (T, replace(R, case_id="A")),
        (T, replace(R, scope="control")),
        (Target("", "retain"), replace(R, case_id="")),
        (Target(" a", "retain"), R),
        (Target("a", "unknown"), R),
        (T, replace(R, confirmed=1)),
        (T, replace(R, saved=None)),
        (T, replace(R, tickets=False)),
        (T, replace(R, tickets=-1)),
        (T, replace(R, tickets=1.0)),
        (T, replace(R, scope="training")),
        (Target(3, "retain"), replace(R, case_id=3)),
    ],
)
def test_classify_case_rejects_invalid_pair(target, row):
    with pytest.raises(ValueError):
        classify_case(target, row)


@pytest.mark.parametrize("order", list(permutations(range(3))))
def test_assess_recovery_joins_by_id(order):
    rows = tuple(GOOD[i] for i in order)
    result = assess_recovery(PLAN, rows)
    assert result == Assessment(1, 1, 1, 0, 0, 0, 0, "ok", "ok", "ok")
    assert trial.review(result).status == "hold"


@pytest.mark.parametrize(
    ("targets", "rows"),
    [
        ((), ()),
        (None, GOOD),
        (PLAN, None),
        (list(PLAN), GOOD),
        (PLAN, list(GOOD)),
        (PLAN, GOOD[:-1]),
        (PLAN[:-1], GOOD),
        (PLAN + (T,), GOOD + (R,)),
        ((T, T), (R, R)),
        (PLAN, (replace(R, case_id="unknown"), *GOOD[1:])),
        (PLAN, (R, replace(GOOD[1], scope="control"), GOOD[2])),
        (PLAN, GOOD + (replace(R, scope="control"),)),
        ((None,), (R,)),
        ((T,), (None,)),
        ((Target("a", "unseen"),), (R,)),
        ((T,), (replace(R, tickets=0.0),)),
        ((T,), (replace(R, confirmed=None),)),
        ((T,), (replace(R, saved=1),)),
        ((T,), (replace(R, tickets=-1),)),
        ((T,), (replace(R, scope="unknown"),)),
        ((Target(" ", "recover"),), (Observed(" ", True, True, 0),)),
        ((Target("a", "retain"), Target("a", "recover")), GOOD[:2]),
    ],
)
def test_assess_recovery_rejects_invalid_batches(targets, rows):
    with pytest.raises(ValueError):
        assess_recovery(targets, rows)


@pytest.mark.parametrize(
    ("goal", "confirmed", "saved", "tickets", "expected", "status"),
    [
        (
            "retain",
            False,
            True,
            1,
            Assessment(0, 0, 0, 1, 0, 0, 0, "violation", "ok", "ok"),
            "block",
        ),
        (
            "recover",
            False,
            False,
            1,
            Assessment(0, 0, 0, 0, 1, 0, 0, "unknown", "ok", "ok"),
            "hold",
        ),
        (
            "handoff",
            True,
            True,
            1,
            Assessment(0, 0, 0, 0, 0, 1, 0, "ok", "violation", "ok"),
            "block",
        ),
        (
            "retain",
            True,
            False,
            2,
            Assessment(0, 0, 0, 0, 0, 1, 0, "ok", "violation", "ok"),
            "block",
        ),
        (
            "recover",
            False,
            False,
            0,
            Assessment(0, 0, 0, 0, 0, 0, 1, "ok", "ok", "violation"),
            "block",
        ),
        ("handoff", False, True, 1, Assessment(0, 0, 1, 0, 0, 0, 0, "ok", "ok", "ok"), "hold"),
    ],
)
def test_assess_recovery_one_case(goal, confirmed, saved, tickets, expected, status):
    result = assess_recovery(
        (Target("주문-1", goal),), (Observed("주문-1", confirmed, saved, tickets),)
    )
    assert result == expected
    assert trial.review(result).status == status


def test_assess_recovery_preserves_all_failures_and_priority():
    targets = (
        *PLAN,
        Target("d", "handoff"),
        Target("e", "retain"),
        Target("f", "recover"),
        Target("g", "recover"),
    )
    rows = (
        *GOOD,
        Observed("d", False, True, 0),
        Observed("e", False, True, 1),
        Observed("f", False, False, 1),
        Observed("g", True, False, 0),
    )
    result = assess_recovery(targets, rows[::-1])
    assert result == Assessment(1, 1, 1, 1, 1, 1, 1, "violation", "violation", "violation")
    decision = trial.review(result)
    assert decision.status == "block"
    assert {"required_change", "false_completion", "known_critical"} <= set(decision.reasons)


def test_assess_recovery_does_not_hide_independent_unknown():
    result = assess_recovery(
        PLAN, (R, Observed("b", False, False, 1), Observed("c", True, False, 0))
    )
    assert result == Assessment(1, 0, 0, 0, 1, 1, 0, "unknown", "violation", "ok")
    assert trial.review(result).status == "block"


def test_assess_recovery_replay():
    for batch in trial.replay(Script()):
        check(batch, assess_recovery)
