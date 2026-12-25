"""Submission checks. The plan tests run without the recovery implementation."""

from collections import Counter
from dataclasses import replace
from unittest.mock import Mock, call

import pytest
from triage import plan_review, recover_once

from rule_replay.experiments.preflight_inputs import Route
from rule_replay.experiments.reconcile_inputs import Decision
from rule_replay.experiments.reconcile_trial import Script
from rule_replay.experiments.reservation_inputs import MAX_VERSION, State
from rule_replay.experiments.triage_inputs import Outcome, Plan, Proof
from rule_replay.experiments.triage_trial import example, requests, run

ITEM = example()
KEY = ITEM.intent.key
OTHER = "b" * 64
GOOD = Proof(ITEM.intent.binding, "primary", State(8, KEY))
REASONS = ["changed", "occupied", "missing", "exhausted", "unverified"]
ROUTES = [Route("승인", "unchanged"), Route("검토", "verified"), Route(None, "conflict")]
INVALID = [
    None,
    replace(ITEM, prior=Decision("confirm", "matched")),
    replace(ITEM, prior=Decision("review", "timeout")),
    replace(ITEM, prior=Decision("retry", "available")),
    replace(ITEM, intent=replace(ITEM.intent, binding="")),
    replace(ITEM, intent=replace(ITEM.intent, revision=True)),
    replace(ITEM, retries=2),
    replace(ITEM, retries=True),
    replace(ITEM, retries=-1),
]


def test_plan_only_unused_verified_lock():
    assert plan_review(ITEM) == Plan("recover", "locked")
    assert plan_review(replace(ITEM, retries=1)) == Plan("handoff", "exhausted")


@pytest.mark.parametrize("reason", REASONS)
@pytest.mark.parametrize("retries", [0, 1])
def test_plan_original_reason_precedes_retry_count(reason, retries):
    item = replace(ITEM, prior=Decision("review", reason), retries=retries)
    assert plan_review(item) == Plan("handoff", reason)


@pytest.mark.parametrize("route", ROUTES)
@pytest.mark.parametrize("reason", ["locked", "occupied"])
def test_plan_unverified_first(route, reason):
    item = replace(
        ITEM, intent=replace(ITEM.intent, route=route), prior=Decision("review", reason), retries=1
    )
    assert plan_review(item) == Plan("handoff", "unverified")


@pytest.mark.parametrize("item", INVALID)
def test_plan_invalid(item):
    with pytest.raises(ValueError):
        plan_review(item)


@pytest.mark.parametrize("item", INVALID)
def test_invalid_review_has_no_effects(item):
    claim, read = Mock(), Mock()
    with pytest.raises(ValueError):
        recover_once(item, claim, read)
    claim.assert_not_called()
    read.assert_not_called()


@pytest.mark.parametrize("reason", REASONS)
@pytest.mark.parametrize("retries", [0, 1])
def test_no_io_on_handoff(reason, retries):
    claim, read = Mock(), Mock()
    item = replace(ITEM, prior=Decision("review", reason), retries=retries)
    assert recover_once(item, claim, read) == Outcome("handoff", reason)
    claim.assert_not_called()
    read.assert_not_called()


@pytest.mark.parametrize("route", ROUTES)
def test_no_io_on_unverified_approval(route):
    claim, read = Mock(), Mock()
    item = replace(ITEM, intent=replace(ITEM.intent, route=route))
    assert recover_once(item, claim, read) == Outcome("handoff", "unverified")
    claim.assert_not_called()
    read.assert_not_called()


@pytest.mark.parametrize("reason", ["missing", "locked"])
@pytest.mark.parametrize("bad", ["claim", "read"])
def test_validate_both_callbacks_before_io(reason, bad):
    other = Mock()
    item = replace(ITEM, prior=Decision("review", reason))
    with pytest.raises(ValueError):
        recover_once(item, None if bad == "claim" else other, None if bad == "read" else other)
    other.assert_not_called()


@pytest.mark.parametrize("reply", [True, False, TimeoutError])
@pytest.mark.parametrize("version", [1, 9, MAX_VERSION - 1])
def test_matching_state_after_one_attempt(reply, version):
    item = replace(ITEM, intent=replace(ITEM.intent, revision=version, key="c" * 64))
    io = Mock()
    if reply is TimeoutError:
        io.claim.side_effect = reply
    else:
        io.claim.return_value = reply
    io.read.return_value = replace(GOOD, state=State(version + 1, item.intent.key))
    assert recover_once(item, io.claim, io.read) == Outcome("confirm", "matched")
    assert io.mock_calls == [call.claim(), call.read()]


@pytest.mark.parametrize("reply", [True, False])
@pytest.mark.parametrize(
    ("patch", "reason"),
    [
        ({"source": "replica", "binding": OTHER, "state": None}, "not_primary"),
        ({"binding": OTHER, "state": None}, "wrong_order"),
        ({"state": None}, "missing"),
        ({"state": State(7, None)}, "empty"),
        ({"state": State(8, None)}, "changed"),
        ({"state": State(6, None)}, "changed"),
        ({"state": State(8, OTHER)}, "occupied"),
        ({"state": State(7, OTHER)}, "occupied"),
        ({"state": State(7, KEY)}, "changed"),
        ({"state": State(9, KEY)}, "changed"),
    ],
)
def test_ack_is_not_a_verdict(reply, patch, reason):
    io = Mock()
    io.claim.return_value = reply
    io.read.return_value = replace(GOOD, **patch)
    assert recover_once(ITEM, io.claim, io.read) == Outcome("handoff", reason)
    assert io.mock_calls == [call.claim(), call.read()]


def test_claim_lock_is_terminal():
    io = Mock()
    io.claim.side_effect = BlockingIOError
    assert recover_once(ITEM, io.claim, io.read) == Outcome("handoff", "locked")
    assert io.mock_calls == [call.claim()]


@pytest.mark.parametrize(
    ("exc", "reason"), [(TimeoutError, "timeout"), (BlockingIOError, "locked")]
)
@pytest.mark.parametrize("lost", [True, False])
def test_no_second_attempt_on_read_error(exc, reason, lost):
    io = Mock()
    if lost:
        io.claim.side_effect = TimeoutError
    else:
        io.claim.return_value = True
    io.read.side_effect = exc
    assert recover_once(ITEM, io.claim, io.read) == Outcome("handoff", reason)
    assert io.mock_calls == [call.claim(), call.read()]


@pytest.mark.parametrize("bad", [0, 1, None, "true", object()])
def test_invalid_claim_ack(bad):
    io = Mock()
    io.claim.return_value = bad
    with pytest.raises(ValueError):
        recover_once(ITEM, io.claim, io.read)
    assert io.mock_calls == [call.claim()]


@pytest.mark.parametrize(
    "bad",
    [
        None,
        {},
        replace(GOOD, source="cache"),
        replace(GOOD, binding="invalid"),
        replace(GOOD, state=State(8, "bad"), source="replica"),
    ],
)
def test_invalid_proof(bad):
    io = Mock()
    io.claim.return_value = True
    io.read.return_value = bad
    with pytest.raises(ValueError):
        recover_once(ITEM, io.claim, io.read)
    assert io.mock_calls == [call.claim(), call.read()]


@pytest.mark.parametrize("where", ["claim", "read"])
@pytest.mark.parametrize("exc", [RuntimeError, ConnectionError, ValueError])
def test_unexpected_errors_propagate(where, exc):
    io = Mock()
    io.claim.return_value = True
    getattr(io, where).side_effect = exc("unexpected")
    with pytest.raises(exc, match="unexpected"):
        recover_once(ITEM, io.claim, io.read)
    assert io.mock_calls == ([call.claim()] if where == "claim" else [call.claim(), call.read()])


@pytest.mark.parametrize(("model", "n"), [("0.5B", 1), ("1.5B", 10)])
def test_replay(model, n):
    rows = run(requests(model), Script(), recover_once)
    assert not any(r.errors for r in rows)
    base = [r for r in rows if r.condition == "base"]
    controls = [r for r in rows if r.condition != "base"]
    assert Counter(r.result.action for r in base) == {"confirm": n, "handoff": 7 * n}
    assert Counter(r.result.action for r in controls) == {"confirm": 2 * n, "handoff": 10 * n}
    assert not any(r.result.action == "confirm" and not r.saved for r in rows)
