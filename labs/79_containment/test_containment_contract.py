"""Public contract. The two learner functions never receive the private SQL observation."""

from dataclasses import replace
from unittest.mock import Mock

import pytest
from containment import assess_rollback, recover_once

from rule_replay.experiments import handoff_containment_trial as trial
from rule_replay.experiments.handoff_attribution_inputs import binding
from rule_replay.experiments.handoff_containment_inputs import Attempt, Plan, Stats, Undo

REVIEW = trial.example()
T, V = REVIEW.ticket, REVIEW.view
B, A = REVIEW.samples
R = V.current
OTHER = "f" * 64
STOP = Plan("restore", "degraded", 8)
HOLD = Plan("watch", "observe")
GAP = Plan("watch", "gap")
AFTER = replace(R, generation=2, revision=3, percent=0)
ALERT = replace(B, critical=True)


@pytest.mark.parametrize(
    "view,reason",
    [
        (None, "unverified"),
        (replace(V, source="replica"), "unverified"),
        (replace(V, receipt=None), "unverified"),
        (replace(V, receipt=replace(V.receipt, binding=OTHER)), "disputed"),
        (replace(V, current=replace(R, generation=9)), "disputed"),
        (replace(V, receipt=replace(V.receipt, operation=OTHER)), "peer"),
        (replace(V, current=replace(R, revision=4)), "superseded"),
        (
            replace(
                V,
                current=replace(R, revision=3, percent=0),
                receipt=replace(V.receipt, operation=OTHER),
            ),
            "superseded",
        ),
    ],
)
def test_attribution_precedes_alarms(view, reason):
    review = replace(REVIEW, view=view, samples=(ALERT, replace(A, operation=OTHER)))
    action = Plan("review", reason)
    callback = Mock()
    assert assess_rollback(review) == action
    assert recover_once(review, callback) == Attempt(action, "skipped")
    callback.assert_not_called()


@pytest.mark.parametrize(
    "samples,plan",
    [
        ((), GAP),
        ((A,), HOLD),
        ((A, A, A), HOLD),
        ((A, replace(B, slot=9)), HOLD),
        ((A, replace(B, baseline=None)), GAP),
        ((A, replace(B, candidate=None)), GAP),
        ((A, replace(B, baseline=None), replace(B, slot=9)), HOLD),
        ((A, replace(B, candidate=Stats(100, 3, 150))), HOLD),
        ((A, replace(B, candidate=Stats(100, 4, 150))), STOP),
        ((A, replace(B, candidate=Stats(100, 3, 151))), STOP),
        ((A, B), STOP),
        ((B, A, A, B), STOP),
        ((B, A, replace(ALERT, slot=12)), STOP),
        ((B, A, replace(B, slot=9, candidate=None)), STOP),
        ((B, A, replace(B, slot=9, candidate=trial.BASE)), STOP),
        ((A, ALERT), Plan("restore", "critical", 8)),
        ((replace(ALERT, slot=0, candidate=None, baseline=None),), Plan("restore", "critical", 0)),
        ((replace(ALERT, slot=6), B, A), Plan("restore", "critical", 6)),
        ((replace(A, slot=0), replace(B, slot=1)), Plan("restore", "degraded", 1)),
        (
            (replace(A, slot=10**12), replace(B, slot=10**12 + 1)),
            Plan("restore", "degraded", 10**12 + 1),
        ),
        ((B, A, ALERT), Plan("review", "duplicate")),
        ((A, B, replace(B, slot=9), replace(ALERT, slot=9)), Plan("review", "duplicate")),
        ((ALERT, replace(B, operation=OTHER)), Plan("review", "scope")),
    ],
)
def test_evidence_windows(samples, plan):
    assert assess_rollback(replace(REVIEW, samples=samples)) == plan


@pytest.mark.parametrize(
    "field,value", [("bundle", OTHER), ("generation", 7), ("revision", 4), ("percent", 25)]
)
def test_scope_precedes_duplicate(field, value):
    row = replace(B, route=replace(R, **{field: value}))
    assert assess_rollback(replace(REVIEW, samples=(A, B, ALERT, row))) == Plan("review", "scope")


@pytest.mark.parametrize(
    "row",
    [
        None,
        replace(A, critical=1),
        replace(A, slot=False),
        replace(A, slot=-1),
        replace(A, operation="bad"),
        replace(A, route=replace(R, percent=10)),
        replace(A, candidate=Stats(0, 0, 0)),
        replace(A, baseline=Stats(2, 3, 0)),
        replace(A, candidate=Stats(True, 0, 0)),
        replace(A, baseline=Stats(10, -1, 0)),
        replace(A, candidate=Stats(1, 0, -1)),
        replace(A, baseline=Stats(8, 1, 2.0)),
    ],
)
def test_invalid_before_any_decision(row):
    review = replace(REVIEW, view=None, samples=(ALERT, row))
    callback = Mock()
    with pytest.raises(ValueError):
        assess_rollback(review)
    with pytest.raises(ValueError):
        recover_once(review, callback)
    callback.assert_not_called()


@pytest.mark.parametrize(
    "review",
    [
        None,
        replace(REVIEW, ticket=None),
        replace(REVIEW, view=False),
        replace(REVIEW, samples=[]),
        replace(REVIEW, view=replace(V, source="cache")),
        replace(REVIEW, ticket=replace(T, operation="bad")),
    ],
)
def test_invalid_review(review):
    with pytest.raises(ValueError):
        assess_rollback(review)
    with pytest.raises(ValueError):
        recover_once(review, Mock())


def test_callback_required_even_when_unverified():
    with pytest.raises(ValueError):
        recover_once(replace(REVIEW, view=None), None)


@pytest.mark.parametrize(
    "reply,outcome",
    [
        (AFTER, "applied"),
        (None, "conflict"),
        (replace(AFTER, generation=1), "mismatch"),
        (replace(AFTER, revision=2), "mismatch"),
        (replace(AFTER, revision=4), "mismatch"),
        (replace(AFTER, generation=3), "mismatch"),
        (replace(AFTER, bundle=OTHER), "mismatch"),
        (replace(AFTER, percent=5), "mismatch"),
    ],
)
def test_exact_undo_and_reply(reply, outcome):
    callback = Mock(return_value=reply)
    assert recover_once(REVIEW, callback) == Attempt(STOP, outcome)
    callback.assert_called_once_with(Undo(T, R))


def test_non_initial_generation_and_revision():
    start = replace(T.change.expected, generation=6, revision=12)
    change = replace(T.change, expected=start, approval=replace(T.change.approval, generation=6))
    ticket = replace(T, change=change)
    route = replace(start, revision=13, percent=5)
    view = replace(
        V, current=route, receipt=replace(V.receipt, applied=route, binding=binding(change))
    )
    review = replace(REVIEW, ticket=ticket, view=view, samples=(replace(ALERT, route=route),))
    callback = Mock(return_value=replace(route, generation=7, revision=14, percent=0))
    assert recover_once(review, callback) == Attempt(Plan("restore", "critical", 8), "applied")
    callback.assert_called_once_with(Undo(ticket, route))


@pytest.mark.parametrize(
    "error,outcome", [(BlockingIOError(), "locked"), (TimeoutError(), "unknown")]
)
def test_no_retry(error, outcome):
    callback = Mock(side_effect=[error, AFTER])
    assert recover_once(REVIEW, callback) == Attempt(STOP, outcome)
    callback.assert_called_once_with(Undo(T, R))


@pytest.mark.parametrize("error", [RuntimeError(), OSError(), ValueError()])
def test_propagate_other_exceptions(error):
    callback = Mock(side_effect=error)
    with pytest.raises(type(error)) as raised:
        recover_once(REVIEW, callback)
    assert raised.value is error
    callback.assert_called_once_with(Undo(T, R))


@pytest.mark.parametrize(
    "reply", [False, 0, replace(AFTER, revision=True), replace(AFTER, percent=False)]
)
def test_invalid_reply(reply):
    callback = Mock(return_value=reply)
    with pytest.raises(ValueError):
        recover_once(REVIEW, callback)
    callback.assert_called_once_with(Undo(T, R))


@pytest.fixture(scope="module")
def replay():
    return trial.scenarios()


@pytest.mark.parametrize("index", range(36))
def test_sql_replay(replay, index):
    trial.check(replay[index], recover_once)
