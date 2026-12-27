"""Public contract. Run explicitly after implementing backfill.py."""

from dataclasses import replace
from unittest.mock import Mock, call

import pytest
from backfill import missing_sequences, restore_gap
from backfill_demo import run

from rule_replay.experiments import handoff_backfill_trial as trial
from rule_replay.experiments.handoff_backfill_inputs import Patch
from rule_replay.experiments.handoff_closure_inputs import Finding, History, Update
from rule_replay.experiments.handoff_inputs import Notice, ticket_for
from rule_replay.experiments.handoff_trial import example
from rule_replay.experiments.reconcile_trial import snapshot
from rule_replay.experiments.triage_inputs import Proof

EVENT = example()
TICKET = ticket_for(EVENT)
KEY = EVENT.incident
PROOF = Proof(EVENT.intent.binding, "primary", snapshot(EVENT.intent, "commit"))


def done(i):
    return Update(i, Notice(TICKET, "recorded"))


def hold(i):
    return Update(i, Notice(TICKET, "hold"))


GAP = History(EVENT, 3, (done(3), hold(1)))
GOOD = Patch(3, (hold(2),))


@pytest.mark.parametrize(
    "through,seqs,limit,expected",
    [
        (0, (), 0, ()),
        (3, (2, 1, 2, 3), 0, ()),
        (3, (3, 1, 3), 1, (2,)),
        (6, (5, 2, 4, 5), 3, (1, 3, 6)),
        (6, (5, 2, 4), 2, None),
        (32, (), 32, tuple(range(1, 33))),
        (33, (), 32, None),
        (1, (), 0, None),
        (10**12, (10**12, 1), 32, None),
        (None, (), 32, None),
        (2, (3,), 1, None),
    ],
)
def test_positions(through, seqs, limit, expected):
    history = History(EVENT, through, tuple(done(i) for i in seqs))
    actual = missing_sequences(history, limit)
    assert actual == expected
    if expected is not None:
        assert type(actual) is tuple and all(type(i) is int for i in actual)


def test_planner_only_counts_positions():
    history = History(EVENT, 2, (done(2), hold(2)))
    assert missing_sequences(history, 1) == (1,)


@pytest.mark.parametrize(
    "history,limit",
    [
        (None, 1),
        (History(EVENT, True, ()), 1),
        (History(EVENT, 3, [done(3)]), 1),
        (History(EVENT, 1, (done(0),)), 1),
        (History(EVENT, 2, (done(True),)), 1),
        (GAP, True),
        (GAP, 1.0),
        (GAP, -1),
        (GAP, 33),
        (GAP, None),
    ],
)
def test_bad_input(history, limit):
    fetch, read = Mock(), Mock()
    with pytest.raises(ValueError):
        missing_sequences(history, limit)
    with pytest.raises(ValueError):
        restore_gap(history, limit, fetch, read)
    fetch.assert_not_called()
    read.assert_not_called()


@pytest.mark.parametrize("fetch,read", [(None, Mock()), (Mock(), 42)])
def test_callbacks_required_even_when_idle(fetch, read):
    with pytest.raises(ValueError):
        restore_gap(History(EVENT, 0, ()), 0, fetch, read)


@pytest.mark.parametrize(
    "history,limit,status,reason,reads",
    [
        (History(EVENT, 0, ()), 0, "pending", "waiting", 0),
        (History(EVENT, 1, (hold(1),)), 1, "pending", "hold", 0),
        (History(EVENT, 1, (done(1), done(1))), 0, "resolved", "matched", 1),
        (History(EVENT, None, (done(3),)), 1, "unknown", "unsealed", 0),
        (History(EVENT, 2, (done(3),)), 1, "unknown", "ahead", 0),
        (History(EVENT, 2, (done(2), hold(2))), 1, "disputed", "conflict", 0),
        (
            History(EVENT, 2, (Update(1, Notice(replace(TICKET, retries=0), "hold")),)),
            1,
            "disputed",
            "stale",
            0,
        ),
        (GAP, 0, "unknown", "budget", 0),
        (History(EVENT, 10**12, (hold(1),)), 32, "unknown", "budget", 0),
    ],
)
def test_skip_source(history, limit, status, reason, reads):
    fetch, read = Mock(), Mock(return_value=PROOF)
    assert restore_gap(history, limit, fetch, read) == Finding(status, reason)
    fetch.assert_not_called()
    assert read.call_args_list == [call()] * reads


@pytest.mark.parametrize(
    "patch,status,reason,reads",
    [
        (GOOD, "resolved", "matched", 1),
        (Patch(3, (hold(2), hold(2))), "resolved", "matched", 1),
        (Patch(3, (hold(2), done(2))), "disputed", "conflict", 0),
        (Patch(3, ()), "unknown", "gap", 0),
        (Patch(None, ()), "unknown", "source_changed", 0),
        (Patch(2, (hold(2),)), "unknown", "source_changed", 0),
        (Patch(4, (done(4),)), "unknown", "source_changed", 0),
        (Patch(3, (hold(2), done(3))), "disputed", "unexpected", 0),
        (Patch(3, (hold(1),)), "disputed", "unexpected", 0),
        (
            Patch(3, (Update(2, Notice(replace(TICKET, incident="a" * 64), "hold")),)),
            "disputed",
            "wrong_ticket",
            0,
        ),
        (
            Patch(3, (Update(2, Notice(replace(TICKET, retries=0), "hold")),)),
            "disputed",
            "stale",
            0,
        ),
        (TimeoutError(), "unknown", "fetch_timeout", 0),
        (BlockingIOError(), "unknown", "fetch_locked", 0),
    ],
)
def test_patch(patch, status, reason, reads):
    trace = Mock()
    trace.fetch.side_effect = [patch]
    trace.read.return_value = PROOF
    assert restore_gap(GAP, 1, trace.fetch, trace.read) == Finding(status, reason)
    assert trace.mock_calls == [call.fetch(KEY, (2,))] + [call.read()] * reads


@pytest.mark.parametrize(
    "updates,status,reason,reads",
    [
        ((done(4), hold(1), done(3)), "resolved", "matched", 1),
        ((hold(4), done(3), done(1)), "pending", "hold", 0),
        ((done(4), hold(1)), "unknown", "gap", 0),
        ((hold(1), done(1)), "disputed", "conflict", 0),
    ],
)
def test_single_batch(updates, status, reason, reads):
    history = History(EVENT, 4, (hold(2), hold(2)))
    fetch = Mock(return_value=Patch(4, updates))
    read = Mock(return_value=PROOF)
    assert restore_gap(history, 3, fetch, read) == Finding(status, reason)
    fetch.assert_called_once_with(KEY, (1, 3, 4))
    assert read.call_args_list == [call()] * reads


@pytest.mark.parametrize(
    "response",
    [None, (), Patch(True, ()), Patch(3, [hold(2)]), Patch(4, (hold(0),)), Patch(3, (None,))],
)
def test_invalid_response_before_decision(response):
    read = Mock()
    with pytest.raises(ValueError):
        restore_gap(GAP, 1, Mock(return_value=response), read)
    read.assert_not_called()


@pytest.mark.parametrize(
    "proof,status,reason",
    [
        (replace(PROOF, source="replica"), "disputed", "not_primary"),
        (replace(PROOF, state=None), "disputed", "missing"),
        (TimeoutError(), "pending", "timeout"),
        (BlockingIOError(), "pending", "locked"),
    ],
)
def test_ledger_still_decides(proof, status, reason):
    read = Mock(side_effect=[proof])
    assert restore_gap(GAP, 1, Mock(return_value=GOOD), read) == Finding(status, reason)
    read.assert_called_once_with()


@pytest.mark.parametrize(
    "fetch_result,proof,error",
    [
        (RuntimeError(), PROOF, RuntimeError),
        (GOOD, RuntimeError(), RuntimeError),
        (GOOD, None, ValueError),
    ],
)
def test_do_not_hide_errors(fetch_result, proof, error):
    with pytest.raises(error) as caught:
        restore_gap(GAP, 1, Mock(side_effect=[fetch_result]), Mock(side_effect=[proof]))

    assert type(caught.value) is error


def test_all_replays():
    run(trial.replay(), grade=True)
