"""Public contract for the two lab 74 functions. No reference implementation."""

from dataclasses import replace
from unittest.mock import Mock, call

import pytest
from finalize import finalize_once, verify_receipt

from rule_replay.experiments.handoff_backfill_inputs import Patch
from rule_replay.experiments.handoff_closure_inputs import Finding, History, Update
from rule_replay.experiments.handoff_finalize_inputs import Guard, Receipt
from rule_replay.experiments.handoff_finalize_trial import replay
from rule_replay.experiments.handoff_inputs import Notice, ticket_for
from rule_replay.experiments.handoff_trial import example
from rule_replay.experiments.reconcile_trial import snapshot
from rule_replay.experiments.triage_inputs import Proof

EVENT = example()
ITEM = EVENT.intent
TICKET = ticket_for(EVENT)
DONE = Notice(TICKET, "recorded")
HOLD = Notice(TICKET, "hold")
PROOF = Proof(ITEM.binding, "primary", snapshot(ITEM, "commit"))
GUARD = Guard(TICKET, 3, ITEM.binding, ITEM.key, ITEM.revision + 1)
CLOSED = Receipt(DONE, 3, PROOF, 3)
OPEN = replace(CLOSED, closed_at=None)
GAP = History(EVENT, 3, (Update(3, DONE), Update(1, HOLD)))
PATCH = Patch(3, (Update(2, HOLD),))
FULL = replace(GAP, updates=GAP.updates + PATCH.updates)
OTHER = replace(DONE, ticket=replace(TICKET, incident="c" * 64))
STALE = replace(DONE, ticket=replace(TICKET, retries=0))
PREFIX = [call.fetch(EVENT.incident, (2,)), call.read(), call.close(GUARD)]


def callbacks(*, fetch=PATCH, read=PROOF, close=CLOSED, lookup=CLOSED):
    record = Mock()
    for key, value in (("fetch", fetch), ("read", read), ("close", close), ("lookup", lookup)):
        getattr(record, key).side_effect = [value]
    return record


def invoke(record, history=GAP, limit=1):
    return finalize_once(history, limit, record.fetch, record.read, record.close, record.lookup)


@pytest.mark.parametrize(
    "receipt,status,reason",
    [
        (CLOSED, "resolved", "closed"),
        (OPEN, "pending", "open"),
        (None, "unknown", "unavailable"),
        (replace(CLOSED, latest=OTHER, through=4), "disputed", "wrong_ticket"),
        (replace(CLOSED, latest=STALE, through=4), "disputed", "stale"),
        (replace(CLOSED, through=4, latest=HOLD), "unknown", "source_changed"),
        (replace(CLOSED, through=2), "unknown", "source_changed"),
        (replace(CLOSED, latest=HOLD), "disputed", "conflict"),
        (replace(CLOSED, proof=replace(PROOF, source="replica")), "disputed", "not_primary"),
        (replace(CLOSED, proof=replace(PROOF, binding="c" * 64)), "disputed", "wrong_order"),
        (replace(CLOSED, proof=replace(PROOF, state=None)), "disputed", "ledger_changed"),
        (
            replace(OPEN, proof=replace(PROOF, state=snapshot(ITEM, "old"))),
            "disputed",
            "ledger_changed",
        ),
        (
            replace(CLOSED, proof=replace(PROOF, state=snapshot(ITEM, "rival"))),
            "disputed",
            "ledger_changed",
        ),
        (
            replace(CLOSED, proof=replace(PROOF, state=replace(PROOF.state, owner=None))),
            "disputed",
            "ledger_changed",
        ),
        (replace(CLOSED, closed_at=1), "disputed", "stale_marker"),
        (replace(CLOSED, closed_at=4), "disputed", "stale_marker"),
    ],
)
def test_receipt_priority(receipt, status, reason):
    expected = Finding(status, reason)
    assert verify_receipt(GUARD, receipt) == expected
    record = callbacks(close=receipt)
    assert invoke(record) == expected
    assert record.mock_calls == PREFIX


@pytest.mark.parametrize(
    "bad",
    [
        None,
        {},
        replace(GUARD, ticket=None),
        replace(GUARD, ticket=replace(TICKET, reason="unverified")),
        replace(GUARD, through=True),
        replace(GUARD, through=0),
        replace(GUARD, binding="bad"),
        replace(GUARD, owner=None),
        replace(GUARD, revision=True),
        replace(GUARD, revision=-1),
    ],
)
def test_invalid_guard_before_missing_reply(bad):
    with pytest.raises(ValueError):
        verify_receipt(bad, None)


@pytest.mark.parametrize(
    "bad",
    [
        False,
        {},
        replace(CLOSED, latest=None),
        replace(CLOSED, latest=replace(DONE, action="bad")),
        replace(CLOSED, through=False),
        replace(CLOSED, closed_at=True),
        replace(CLOSED, through=4, closed_at=-1),
        replace(CLOSED, proof=None),
        replace(CLOSED, proof=replace(PROOF, state=replace(PROOF.state, revision=True))),
    ],
)
def test_invalid_receipt_no_second_attempt(bad):
    with pytest.raises(ValueError):
        verify_receipt(GUARD, bad)
    record = callbacks(close=bad)
    with pytest.raises(ValueError):
        invoke(record)
    assert record.mock_calls == PREFIX


@pytest.mark.parametrize(
    "history,limit,patch,status,reason,calls",
    [
        (GAP, 0, PATCH, "unknown", "budget", []),
        (GAP, 1, Patch(4, PATCH.updates), "unknown", "source_changed", PREFIX[:1]),
        (GAP, 1, Patch(3, ()), "unknown", "gap", PREFIX[:1]),
        (GAP, 1, TimeoutError(), "unknown", "fetch_timeout", PREFIX[:1]),
        (GAP, 1, BlockingIOError(), "unknown", "fetch_locked", PREFIX[:1]),
        (GAP, 1, Patch(3, (Update(2, OTHER),)), "disputed", "wrong_ticket", PREFIX[:1]),
        (History(EVENT, 0, ()), 1, PATCH, "pending", "waiting", []),
        (History(EVENT, None, ()), 1, PATCH, "unknown", "unsealed", []),
        (History(EVENT, 1, (Update(1, HOLD),)), 1, PATCH, "pending", "hold", []),
        (
            History(EVENT, 1, (Update(1, DONE), Update(1, HOLD))),
            1,
            PATCH,
            "disputed",
            "conflict",
            [],
        ),
    ],
)
def test_prior_stops(history, limit, patch, status, reason, calls):
    record = callbacks(fetch=patch)
    assert invoke(record, history, limit) == Finding(status, reason)
    assert record.mock_calls == calls


@pytest.mark.parametrize(
    "proof,status,reason",
    [
        (TimeoutError(), "pending", "timeout"),
        (BlockingIOError(), "pending", "locked"),
        (replace(PROOF, state=None), "disputed", "missing"),
        (replace(PROOF, source="replica"), "disputed", "not_primary"),
        (replace(PROOF, state=snapshot(ITEM, "rollback")), "disputed", "empty"),
    ],
)
def test_bad_initial_read_never_closes(proof, status, reason):
    record = callbacks(read=proof)
    assert invoke(record) == Finding(status, reason)
    assert record.mock_calls == PREFIX[:2]


@pytest.mark.parametrize("last", [1, 2, 5])
def test_complete_history_uses_original_conditions(last):
    item = replace(ITEM, revision=33, binding="a" * 64, key="b" * 64)
    event = replace(EVENT, intent=item, incident="e" * 64)
    done = Notice(ticket_for(event), "recorded")
    history = History(event, last, tuple(Update(i, done) for i in range(last, 0, -1)))
    proof = Proof(item.binding, "primary", snapshot(item, "commit"))
    guard = Guard(done.ticket, last, item.binding, item.key, 34)
    record = callbacks(read=proof, close=Receipt(done, last, proof, last))
    assert invoke(record, history, 0) == Finding("resolved", "closed")
    assert record.mock_calls == [call.read(), call.close(guard)]


@pytest.mark.parametrize(
    "receipt,status,reason",
    [
        (CLOSED, "resolved", "closed"),
        (OPEN, "pending", "open"),
        (None, "unknown", "unavailable"),
        (replace(CLOSED, through=4, latest=HOLD), "unknown", "source_changed"),
        (replace(CLOSED, closed_at=2), "disputed", "stale_marker"),
        (replace(CLOSED, proof=replace(PROOF, state=None)), "disputed", "ledger_changed"),
        (TimeoutError(), "unknown", "lookup_timeout"),
        (BlockingIOError(), "unknown", "lookup_locked"),
    ],
)
def test_lost_reply_uses_one_lookup(receipt, status, reason):
    record = callbacks(close=TimeoutError(), lookup=receipt)
    assert invoke(record) == Finding(status, reason)
    assert record.mock_calls == PREFIX + [call.lookup(EVENT.incident)]


def test_lock_before_commit():
    record = callbacks(close=BlockingIOError())
    assert invoke(record) == Finding("pending", "close_locked")
    assert record.mock_calls == PREFIX


@pytest.mark.parametrize("key", ["fetch", "read", "close", "lookup"])
def test_unexpected_exception_propagates(key):
    error = RuntimeError("upstream")
    record = callbacks(close=TimeoutError())
    getattr(record, key).side_effect = error
    with pytest.raises(RuntimeError) as caught:
        invoke(record)
    assert caught.value is error


@pytest.mark.parametrize("index", range(4))
def test_callbacks_checked_before_early_return(index):
    callbacks = [Mock() for _ in range(4)]
    callbacks[index] = None
    with pytest.raises(ValueError):
        finalize_once(History(EVENT, 0, ()), 1, *callbacks)
    assert all(not cb.called for cb in callbacks if cb is not None)


@pytest.mark.parametrize("history,limit", [(None, 1), (FULL, False), (GAP, 33), (GAP, -1)])
def test_invalid_request(history, limit):
    record = callbacks()
    with pytest.raises(ValueError):
        invoke(record, history, limit)
    assert record.mock_calls == []


def test_invalid_lookup():
    record = callbacks(close=TimeoutError(), lookup={})
    with pytest.raises(ValueError):
        invoke(record)
    assert record.mock_calls == PREFIX + [call.lookup(EVENT.incident)]


def test_sql_replay():
    runs = replay(finalize=finalize_once)
    for run in runs:
        assert run.groups[0].summary.pending == run.cases
        for group in run.groups:
            closed = group.condition in ("steady", "peer", "lost_commit")
            blocked = group.condition == "lost_reopen"
            assert group.summary.resolved == (run.orders if closed else 0)
            assert group.summary.unsupported == (run.orders if blocked else 0)
            assert group.decision.status == ("block" if blocked else "hold")
