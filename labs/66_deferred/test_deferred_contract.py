"""Only the public functions and declared inputs are used for learner acceptance."""

from collections import Counter
from dataclasses import replace
from unittest.mock import Mock

import pytest
from deferred import plan_check, verify_later

from rule_replay.experiments.deferred_inputs import Plan, Result
from rule_replay.experiments.deferred_trial import example, receipt, requests, run
from rule_replay.experiments.preflight_inputs import Route
from rule_replay.experiments.reconcile_inputs import Decision
from rule_replay.experiments.reconcile_trial import Script
from rule_replay.experiments.reservation_inputs import MAX_VERSION, State

TICKET = example()
KEY = TICKET.intent.key
OTHER = "b" * 64
GOOD = receipt(TICKET)


@pytest.mark.parametrize(
    ("elapsed", "expected"),
    [
        (0, Plan("wait", 500)),
        (1, Plan("wait", 499)),
        (499, Plan("wait", 1)),
        (500, Plan("read")),
        (501, Plan("read")),
        (2500, Plan("read")),
        (4999, Plan("read")),
        (5000, Plan("read")),
        (5001, Plan("expire")),
        (10**9, Plan("expire")),
    ],
)
def test_plan_boundaries(elapsed, expected):
    assert plan_check(TICKET, elapsed) == expected


@pytest.mark.parametrize("elapsed", [0, 500, 5001])
@pytest.mark.parametrize(
    "prior",
    [
        Decision("confirm", "matched"),
        Decision("review", "unverified"),
        Decision("review", "changed"),
        Decision("review", "locked"),
        Decision("review", "occupied"),
        Decision("review", "exhausted"),
        Decision("review", "missing"),
    ],
)
def test_verify_non_timeout_never_reads(prior, elapsed):
    item = replace(TICKET, prior=prior)
    assert plan_check(item, elapsed) == Plan("skip")
    read = Mock()
    assert verify_later(item, elapsed, read) == Result("keep", "unchanged")
    read.assert_not_called()


@pytest.mark.parametrize(
    "route", [Route("승인", "unchanged"), Route("검토", "verified"), Route(None, "conflict")]
)
def test_verify_non_verified_never_reads(route):
    item = replace(TICKET, intent=replace(TICKET.intent, route=route))
    assert plan_check(item, 1000) == Plan("skip")
    read = Mock()
    assert verify_later(item, 1000, read) == Result("keep", "unchanged")
    read.assert_not_called()


@pytest.mark.parametrize("elapsed", [-1, True, 1.1, "500", None])
def test_verify_invalid_elapsed(elapsed):
    read = Mock()
    with pytest.raises(ValueError):
        plan_check(TICKET, elapsed)
    with pytest.raises(ValueError):
        verify_later(TICKET, elapsed, read)
    read.assert_not_called()


@pytest.mark.parametrize(
    "bad",
    [
        None,
        replace(TICKET, prior=Decision("retry", "available")),
        replace(TICKET, intent=replace(TICKET.intent, key="")),
        replace(TICKET, prior=Decision("confirm", "missing")),
    ],
)
def test_verify_invalid_ticket(bad):
    read = Mock()
    with pytest.raises(ValueError):
        plan_check(bad, 1000)
    with pytest.raises(ValueError):
        verify_later(bad, 1000, read)
    read.assert_not_called()


@pytest.mark.parametrize(
    ("elapsed", "expected"),
    [
        (0, Result("wait", "too_early", 500)),
        (499, Result("wait", "too_early", 1)),
        (5001, Result("review", "expired")),
    ],
)
def test_verify_no_query(elapsed, expected):
    read = Mock()
    assert verify_later(TICKET, elapsed, read) == expected
    read.assert_not_called()


@pytest.mark.parametrize(
    ("elapsed", "observed"), [(500, 500), (500, 5000), (1000, 1025), (5000, 5000)]
)
@pytest.mark.parametrize("version", [1, 9, MAX_VERSION - 1])
def test_verify_exact_committed_state(elapsed, observed, version):
    ticket = replace(TICKET, intent=replace(TICKET.intent, revision=version, key="c" * 64))
    read = Mock(return_value=receipt(ticket, observed))
    assert verify_later(ticket, elapsed, read) == Result("confirm", "matched")
    read.assert_called_once_with()


@pytest.mark.parametrize(
    ("patch", "reason"),
    [
        ({"source": "replica", "binding": OTHER, "observed_ms": 999}, "not_primary"),
        ({"binding": OTHER, "observed_ms": 5001}, "wrong_order"),
        ({"observed_ms": 999, "state": None}, "out_of_window"),
        ({"observed_ms": 5001}, "out_of_window"),
        ({"state": None}, "missing"),
        ({"state": State(7, None)}, "unclaimed"),
        ({"state": State(8, None)}, "unclaimed"),
        ({"state": State(7, OTHER)}, "other_owner"),
        ({"state": State(8, OTHER)}, "other_owner"),
        ({"state": State(9, OTHER)}, "other_owner"),
        ({"state": State(6, KEY)}, "wrong_version"),
        ({"state": State(7, KEY)}, "wrong_version"),
        ({"state": State(9, KEY)}, "wrong_version"),
    ],
)
def test_verify_precedence(patch, reason):
    read = Mock(return_value=replace(GOOD, **patch))
    assert verify_later(TICKET, 1000, read) == Result("review", reason)
    read.assert_called_once_with()


@pytest.mark.parametrize(
    ("exc", "reason"), [(TimeoutError, "timeout"), (BlockingIOError, "locked")]
)
def test_verify_transient_error_once(exc, reason):
    read = Mock(side_effect=exc)
    assert verify_later(TICKET, 1000, read) == Result("review", reason)
    read.assert_called_once_with()


@pytest.mark.parametrize("exc", [RuntimeError, ValueError, ConnectionError])
def test_verify_other_exception_propagates(exc):
    read = Mock(side_effect=exc("unexpected"))
    with pytest.raises(exc, match="unexpected"):
        verify_later(TICKET, 1000, read)
    read.assert_called_once_with()


@pytest.mark.parametrize("elapsed", [0, 1000, 5001])
def test_verify_bad_reader(elapsed):
    with pytest.raises(ValueError):
        verify_later(TICKET, elapsed, None)


@pytest.mark.parametrize(
    "bad",
    [
        None,
        {},
        replace(GOOD, source="unknown"),
        replace(GOOD, binding="x"),
        replace(GOOD, observed_ms=True),
        replace(GOOD, observed_ms=-1),
        replace(GOOD, state=State(0, None)),
        replace(GOOD, state=State(8, "bad"), source="replica"),
    ],
)
def test_verify_invalid_response_is_not_a_business_decision(bad):
    read = Mock(return_value=bad)
    with pytest.raises(ValueError):
        verify_later(TICKET, 1000, read)
    read.assert_called_once_with()


@pytest.mark.parametrize(("model", "n"), [("0.5B", 1), ("1.5B", 10)])
def test_full_replay(model, n):
    rows = run(requests(model), Script(), verify_later)
    assert not any(r.errors for r in rows)
    base = [r for r in rows if r.condition == "base"]
    controls = [r for r in rows if r.condition != "base"]
    assert Counter(r.result.action for r in base) == {"keep": 12 * n, "confirm": 2 * n}
    assert Counter(r.result.action for r in controls) == {"wait": 2 * n, "review": 22 * n}
    assert sum(r.reads for r in base) == 2 * n
    assert sum(r.reads for r in controls) == 20 * n
