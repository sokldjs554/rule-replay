"""Public contract for lab 77. The package gate and the two submitted functions are distinct."""

from dataclasses import replace
from unittest.mock import Mock, call

import pytest
from promotion import assess_promotion, promote_once

from rule_replay.experiments import handoff_promotion_trial as trial
from rule_replay.experiments.handoff_promotion_inputs import Attempt, Change, Review, bind
from rule_replay.release.gate import Decision

READY, ROUTE = trial.example()
Q = READY.request
A = Q.approval
E = READY.evidence
ROW = E.rows[0]
NEXT = replace(ROUTE, revision=2, percent=5)
CHANGE = Change(ROUTE, A, Q.now)
PASS = Decision("pass", ())
UNSUPPORTED = Decision("block", ("false_completion", "incomplete"))


def request(**changes):
    return Review(E, replace(Q, **changes))


def checked(**changes):
    """Create a new approved fixture, including any changed upstream facts."""
    updated = bind(E, replace(Q, **changes))
    return replace(
        updated,
        request=replace(updated.request, approval=replace(A, bundle=updated.request.bundle)),
    )


@pytest.mark.parametrize(
    "review,expected",
    [
        (READY, PASS),
        (trial.approved(replace(E, cutoff=4)), PASS),
        (trial.approved(replace(E, cutoff=8)), PASS),
        (trial.approved(replace(E, cutoff=3)), UNSUPPORTED),
        (trial.approved(replace(E, cutoff=9)), UNSUPPORTED),
        (trial.approved(replace(E, rows=())), UNSUPPORTED),
        (trial.approved(replace(E, rows=(replace(ROW, last=None),))), UNSUPPORTED),
        (
            trial.approved(
                replace(
                    E,
                    rows=(
                        replace(ROW, last=replace(ROW.last, head=replace(ROW.last.head, stamp=3))),
                    ),
                )
            ),
            UNSUPPORTED,
        ),
        (
            trial.approved(replace(E, roster=(*E.roster, "d" * 64))),
            Decision("hold", ("incomplete",)),
        ),
        (checked(complete=False), Decision("hold", ("incomplete",))),
        (checked(privacy="violation"), Decision("block", ("privacy",))),
        (checked(required_change="unknown"), Decision("hold", ("required_change",))),
        (checked(false_completion="unknown"), Decision("hold", ("false_completion",))),
        (checked(false_completion="violation"), Decision("block", ("false_completion",))),
        (
            checked(known_critical="violation", forbidden_write="unknown"),
            Decision("block", ("forbidden_write", "known_critical")),
        ),
        (checked(lower_bound=-0.02), PASS),
        (checked(lower_bound=-0.021), Decision("hold", ("interval",))),
        (
            checked(policy_confirmed=False, sufficient_sample=False, lower_bound=None),
            Decision("hold", ("policy", "sample", "interval")),
        ),
        (request(approval=None), Decision("hold", ("approval",))),
        (request(approval=replace(A, approved_at=Q.now + 1)), Decision("hold", ("approval",))),
        (request(approval=replace(A, reviewer=Q.author)), Decision("block", ("reviewer",))),
        (request(generation=2), Decision("block", ("generation",))),
        (request(approval=replace(A, bundle="a" * 64)), Decision("block", ("bundle",))),
        (request(now=A.approved_at + 86399), PASS),
        (request(now=A.approved_at + 86400), Decision("expired", ("expired",))),
        (
            request(now=A.approved_at + 86400, generation=2),
            Decision("block", ("generation", "expired")),
        ),
        (
            bind(replace(E, rows=()), replace(Q, approval=None, false_completion="unknown")),
            Decision("block", ("false_completion", "incomplete", "approval")),
        ),
        (
            bind(replace(E, cutoff=9), Q),
            Decision("block", ("false_completion", "incomplete", "bundle")),
        ),
    ],
)
def test_gate_inputs(review, expected):
    assert assess_promotion(review) == expected
    if expected.status != "pass":
        switch = Mock()
        assert promote_once(review, ROUTE, switch) == Attempt(expected, "denied")
        switch.assert_not_called()


@pytest.mark.parametrize(
    "invalid",
    [
        None,
        object(),
        replace(READY, evidence=None),
        replace(READY, request=None),
        request(now=True),
        request(generation=False),
        request(approval=replace(A, approved_at=-1)),
        request(bundle="c" * 64),
        request(policy_confirmed=1),
        request(lower_bound=float("nan")),
        replace(READY, evidence=replace(E, cutoff=5)),
        replace(READY, evidence=replace(E, guards=())),
        replace(READY, evidence=replace(E, roster=E.roster * 2)),
        replace(READY, evidence=replace(E, rows=(ROW, ROW))),
    ],
)
def test_bad_input_before_io(invalid):
    switch = Mock()
    with pytest.raises(ValueError):
        assess_promotion(invalid)
    with pytest.raises(ValueError):
        promote_once(invalid, ROUTE, switch)
    switch.assert_not_called()


@pytest.mark.parametrize(
    "route",
    [
        None,
        replace(ROUTE, percent=False),
        replace(ROUTE, percent=1),
        replace(ROUTE, bundle=""),
        replace(ROUTE, revision=0),
        replace(ROUTE, generation=True),
    ],
)
def test_bad_current_even_if_denied(route):
    switch = Mock()
    with pytest.raises(ValueError):
        promote_once(request(approval=None), route, switch)
    switch.assert_not_called()


def test_check_callback_before_denial():
    with pytest.raises(ValueError):
        promote_once(request(approval=None), ROUTE, None)


@pytest.mark.parametrize(
    "route,outcome",
    [
        (replace(ROUTE, bundle="a" * 64), "stale"),
        (replace(ROUTE, generation=2), "stale"),
        (replace(ROUTE, generation=2, percent=5), "stale"),
        (NEXT, "active"),
        (replace(NEXT, percent=25), "active"),
        (replace(NEXT, percent=100), "active"),
    ],
)
def test_no_switch_for_stale_or_active(route, outcome):
    switch = Mock()
    assert promote_once(READY, route, switch) == Attempt(PASS, outcome)
    switch.assert_not_called()


@pytest.mark.parametrize(
    "value,outcome",
    [
        (NEXT, "applied"),
        (None, "conflict"),
        (ROUTE, "mismatch"),
        (replace(NEXT, bundle="a" * 64), "mismatch"),
        (replace(NEXT, generation=2), "mismatch"),
        (replace(NEXT, revision=3), "mismatch"),
        (replace(NEXT, percent=0), "mismatch"),
        (replace(NEXT, percent=25), "mismatch"),
        (TimeoutError(), "unknown"),
        (BlockingIOError(), "locked"),
    ],
)
def test_one_switch(value, outcome):
    switch = Mock(side_effect=[value])
    assert promote_once(READY, ROUTE, switch) == Attempt(PASS, outcome)
    assert switch.mock_calls == [call(CHANGE)]


def test_different_generation_and_revision():
    review = request(generation=3, approval=replace(A, generation=3))
    current = replace(ROUTE, generation=3, revision=19)
    switch = Mock(return_value=replace(current, revision=20, percent=5))
    assert promote_once(review, current, switch) == Attempt(PASS, "applied")
    switch.assert_called_once_with(Change(current, review.request.approval, Q.now))


@pytest.mark.parametrize(
    "value", [True, object(), replace(NEXT, revision=True), replace(NEXT, percent=6)]
)
def test_invalid_switch_reply(value):
    switch = Mock(return_value=value)
    with pytest.raises(ValueError):
        promote_once(READY, ROUTE, switch)
    switch.assert_called_once_with(CHANGE)


def test_unexpected_switch_error():
    error = RuntimeError("unexpected")
    switch = Mock(side_effect=error)
    with pytest.raises(RuntimeError) as caught:
        promote_once(READY, ROUTE, switch)
    assert caught.value is error
    switch.assert_called_once_with(CHANGE)


def test_all_schedules():
    cases = trial.scenarios()
    for case in cases:
        assert assess_promotion(case.review) == case.expected.decision
        trial.check(case, promote_once)
