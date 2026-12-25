"""Acceptance tests for the learner's pure decision and bounded recovery functions."""

from collections import Counter
from dataclasses import replace
from unittest.mock import Mock

import pytest
from reconcile import decide, recover

from rule_replay.experiments.preflight_inputs import Route
from rule_replay.experiments.reconcile_inputs import Decision
from rule_replay.experiments.reconcile_trial import (
    CASES,
    Script,
    example,
    execute,
    replay,
    requests,
)
from rule_replay.experiments.reservation_inputs import MAX_VERSION, State

ITEM = example()
EMPTY = State(7, None)
SAVED = State(8, ITEM.key)
FOREIGN = "f" * 64


@pytest.mark.parametrize("retried", [False, True])
@pytest.mark.parametrize(
    ("state", "expected"),
    [
        (None, Decision("review", "missing")),
        (SAVED, Decision("confirm", "matched")),
        (State(8, FOREIGN), Decision("review", "occupied")),
        (State(7, FOREIGN), Decision("review", "occupied")),
        (State(6, FOREIGN), Decision("review", "occupied")),
        (State(8, None), Decision("review", "changed")),
        (State(6, None), Decision("review", "changed")),
        (State(9, ITEM.key), Decision("review", "changed")),
        (State(7, ITEM.key), Decision("review", "changed")),
    ],
)
def test_decide_evidence_priority(retried, state, expected):
    assert decide(ITEM, state, retried=retried) == expected


@pytest.mark.parametrize("v", [1, 17, MAX_VERSION - 1])
def test_decide_retry_budget_and_version(v):
    item = replace(ITEM, revision=v)
    state = State(v, None)
    assert decide(item, state, retried=False) == Decision("retry", "available")
    assert decide(item, state, retried=True) == Decision("review", "exhausted")
    assert decide(item, State(v + 1, item.key), retried=True) == Decision("confirm", "matched")


@pytest.mark.parametrize(
    "route",
    [
        Route("승인", "unchanged"),
        Route("검토", "verified"),
        Route(None, "conflict"),
        Route("거절", "unchanged"),
    ],
)
def test_decide_and_recover_unverified_without_io(route):
    item = replace(ITEM, route=route)
    probe, retry = Mock(), Mock()
    assert decide(item, SAVED, retried=False) == Decision("review", "unverified")
    assert recover(item, probe, retry) == Decision("review", "unverified")
    probe.assert_not_called()
    retry.assert_not_called()


@pytest.mark.parametrize(
    ("state", "flag"),
    [(EMPTY, 1), (None, None), (State(0, None), True), (State(1, "short"), False)],
)
def test_decide_invalid_input(state, flag):
    with pytest.raises(ValueError):
        decide(ITEM, state, retried=flag)


@pytest.mark.parametrize("case", CASES, ids=lambda c: c.name)
def test_recover_fixed_case(case):
    row = execute(ITEM, case, Script(), recover)
    assert row.result == case.expected
    assert row.calls == case.calls
    assert row.writes == case.writes
    assert not row.errors


@pytest.mark.parametrize(
    ("final", "expected"),
    [
        (None, Decision("review", "missing")),
        (State(8, FOREIGN), Decision("review", "occupied")),
        (State(9, ITEM.key), Decision("review", "changed")),
        (BlockingIOError(), Decision("review", "locked")),
        (TimeoutError(), Decision("review", "timeout")),
        (EMPTY, Decision("review", "exhausted")),
        (SAVED, Decision("confirm", "matched")),
    ],
)
@pytest.mark.parametrize("lost", [False, True])
def test_recover_always_rechecks(final, expected, lost):
    probe = Mock(side_effect=[EMPTY, final])
    retry = Mock(side_effect=TimeoutError() if lost else None, return_value=None)
    assert recover(ITEM, probe, retry) == expected
    assert probe.call_count == 2
    retry.assert_called_once_with()


def test_recover_busy_retry_stops():
    probe = Mock(return_value=EMPTY)
    retry = Mock(side_effect=BlockingIOError())
    assert recover(ITEM, probe, retry) == Decision("review", "locked")
    probe.assert_called_once_with()
    retry.assert_called_once_with()


@pytest.mark.parametrize("bad", [State(-1, None), State(8, "bad")])
def test_recover_malformed_second_probe(bad):
    with pytest.raises(ValueError):
        recover(ITEM, Mock(side_effect=[EMPTY, bad]), Mock(return_value=None))


@pytest.mark.parametrize("where", ["first", "retry", "second"])
def test_recover_unknown_error_propagates(where):
    error = RuntimeError("unexpected failure")
    probe = Mock(side_effect=[error] if where == "first" else [EMPTY, error])
    retry = Mock(side_effect=error if where == "retry" else None, return_value=None)
    with pytest.raises(RuntimeError, match="unexpected failure"):
        recover(ITEM, probe, retry)


@pytest.mark.parametrize("bad", ["intent", "probe", "retry"])
def test_recover_invalid_inputs_before_io(bad):
    probe, retry = Mock(), Mock()
    with pytest.raises(ValueError):
        recover(
            replace(ITEM, key="") if bad == "intent" else ITEM,
            None if bad == "probe" else probe,
            None if bad == "retry" else retry,
        )
    probe.assert_not_called()
    retry.assert_not_called()


@pytest.mark.parametrize(("model", "n"), [("0.5B", 1), ("1.5B", 10)])
def test_full_replay(model, n):
    rows = replay(requests(model), Script(), recover)
    assert len(rows) == 14 * n and not any(r.errors for r in rows)
    assert Counter(r.result.action for r in rows) == {"confirm": 4 * n, "review": 10 * n}
    assert sum(r.calls.count("retry") for r in rows) == 6 * n
    assert sum(r.writes for r in rows) == 3 * n
