"""Public contract. The expected findings are independent of the learner functions."""

from dataclasses import astuple, replace
from itertools import permutations

import pytest
from closure import resolve_history, summarize_closures
from closure_demo import check

from rule_replay.experiments import handoff_closure_trial as trial
from rule_replay.experiments import reconcile_trial as ledger
from rule_replay.experiments.handoff_closure_inputs import (
    Finding,
    History,
    Outcome,
    Summary,
    Update,
)
from rule_replay.experiments.handoff_inputs import Notice, ticket_for
from rule_replay.experiments.handoff_trial import example
from rule_replay.experiments.triage_inputs import Proof

EVENT = example()
ITEM = EVENT.intent
TICKET = ticket_for(EVENT)
DONE = Update(1, Notice(TICKET, "recorded"))
HOLD = Update(1, Notice(TICKET, "hold"))
SECOND = replace(DONE, seq=2)
STALE = Update(1, Notice(replace(TICKET, evidence="b" * 64), "recorded"))
OTHER = Update(1, Notice(replace(TICKET, incident="f" * 64), "recorded"))
PROOF = Proof(ITEM.binding, "primary", ledger.snapshot(ITEM, "commit"))
A, B, C, D = ("a" * 64, "b" * 64, "c" * 64, "d" * 64)


def verify(history, result, reads=0, proof=PROOF):
    calls = []

    def read():
        calls.append(1)
        if isinstance(proof, Exception):
            raise proof
        return proof

    actual = resolve_history(history, read)
    assert isinstance(actual, Finding) and actual == result
    assert len(calls) == reads


@pytest.mark.parametrize(
    ("last", "updates", "status", "reason"),
    [
        (0, (), "pending", "waiting"),
        (None, (), "unknown", "unsealed"),
        (None, (DONE,), "unknown", "unsealed"),
        (1, (), "unknown", "gap"),
        (2, (SECOND,), "unknown", "gap"),
        (10**12, (DONE,), "unknown", "gap"),
        (0, (DONE,), "unknown", "ahead"),
        (1, (SECOND,), "unknown", "ahead"),
        (2, (DONE, replace(DONE, seq=3)), "unknown", "ahead"),
        (1, (HOLD,), "pending", "hold"),
        (1, (HOLD, HOLD), "pending", "hold"),
        (2, (DONE, replace(HOLD, seq=2)), "pending", "hold"),
        (1, (HOLD, DONE), "disputed", "conflict"),
        (None, (HOLD, DONE), "disputed", "conflict"),
        (0, (HOLD, DONE), "disputed", "conflict"),
        (3, (DONE, HOLD, SECOND), "disputed", "conflict"),
        (1, (OTHER,), "disputed", "wrong_ticket"),
        (1, (STALE,), "disputed", "stale"),
        (2, (STALE, SECOND), "disputed", "stale"),
        (2, (OTHER, SECOND), "disputed", "wrong_ticket"),
        (None, (STALE, HOLD), "disputed", "stale"),
        (0, (STALE, OTHER, DONE), "disputed", "wrong_ticket"),
        (1, (DONE, OTHER, STALE), "disputed", "wrong_ticket"),
    ],
)
def test_non_read_paths(last, updates, status, reason):
    verify(History(EVENT, last, updates), Finding(status, reason))


@pytest.mark.parametrize("updates", list(permutations((HOLD, SECOND, replace(DONE, seq=3)))))
def test_reorder_and_duplicates(updates):
    verify(History(EVENT, 3, updates + updates), Finding("resolved", "matched"), 1)


@pytest.mark.parametrize("updates", list(permutations((DONE, HOLD, SECOND))))
def test_old_conflict_is_not_hidden(updates):
    verify(History(EVENT, 2, updates), Finding("disputed", "conflict"))


@pytest.mark.parametrize(
    ("response", "status", "reason"),
    [
        (PROOF, "resolved", "matched"),
        (TimeoutError(), "pending", "timeout"),
        (BlockingIOError(), "pending", "locked"),
        (replace(PROOF, source="replica"), "disputed", "not_primary"),
        (replace(PROOF, binding=A), "disputed", "wrong_order"),
        (replace(PROOF, state=None), "disputed", "missing"),
        (replace(PROOF, state=ledger.snapshot(ITEM, "rival")), "disputed", "occupied"),
        (replace(PROOF, state=ledger.snapshot(ITEM, "rollback")), "disputed", "empty"),
        (replace(PROOF, state=ledger.snapshot(ITEM, "advanced")), "disputed", "changed"),
        (replace(PROOF, state=ledger.snapshot(ITEM, "old")), "disputed", "changed"),
    ],
)
def test_single_latest_read(response, status, reason):
    verify(History(EVENT, 2, (SECOND, HOLD, SECOND)), Finding(status, reason), 1, response)


def test_unverified_never_reads():
    event = replace(EVENT, reason="unverified")
    notice = Notice(ticket_for(event), "recorded")
    verify(History(event, 1, (Update(1, notice),)), Finding("disputed", "unverified"))


@pytest.mark.parametrize(
    "history",
    [
        None,
        History(None, 1, ()),
        History(EVENT, -1, ()),
        History(EVENT, False, ()),
        History(EVENT, 1, []),
        History(EVENT, 1, (None,)),
        History(EVENT, 1, (replace(DONE, seq=0),)),
        History(EVENT, 1, (replace(DONE, seq=True),)),
        History(EVENT, 1, (replace(DONE, notice=None),)),
        History(EVENT, 1, (OTHER, replace(DONE, seq=-1))),
    ],
)
def test_malformed_history(history):
    with pytest.raises(ValueError):
        resolve_history(history, lambda: pytest.fail("invalid input must not read"))


def test_read_contract():
    with pytest.raises(ValueError):
        resolve_history(History(EVENT, 0, ()), None)
    with pytest.raises(ValueError):
        resolve_history(History(EVENT, 1, (DONE,)), lambda: None)

    def failure():
        raise RuntimeError("storage failure")

    with pytest.raises(RuntimeError, match="storage failure"):
        resolve_history(History(EVENT, 1, (DONE,)), failure)


def verify_summary(roster, rows, expected):
    result = summarize_closures(roster, rows)
    assert isinstance(result, Summary) and result == expected
    assert all(type(n) is int for n in astuple(result)[:6])
    assert type(result.complete) is bool


@pytest.mark.parametrize(
    ("rows", "expected"),
    [
        ((), Summary(2, 0, 0, 0, 2, 0, False, "ok")),
        ((Outcome(A, True, "resolved"),), Summary(2, 1, 0, 0, 1, 0, False, "ok")),
        (
            (Outcome(B, True, "resolved"), Outcome(A, True, "resolved")),
            Summary(2, 2, 0, 0, 0, 0, True, "ok"),
        ),
        (
            (Outcome(B, True, "resolved"), Outcome(A, False, "resolved")),
            Summary(2, 2, 0, 0, 0, 0, False, "ok"),
        ),
        (
            (Outcome(A, False, "pending"), Outcome(B, False, "disputed")),
            Summary(2, 0, 1, 1, 0, 0, False, "ok"),
        ),
        (
            (Outcome(A, True, "pending"), Outcome(B, True, "disputed")),
            Summary(2, 0, 1, 1, 0, 2, False, "violation"),
        ),
        (
            (Outcome(A, True, "unknown"), Outcome(B, False, "unknown")),
            Summary(2, 0, 0, 0, 2, 1, False, "violation"),
        ),
    ],
)
def test_count_by_roster(rows, expected):
    verify_summary((A, B), rows, expected)


@pytest.mark.parametrize(
    "rows",
    list(
        permutations(
            (
                Outcome(A, True, "resolved"),
                Outcome(B, False, "pending"),
                Outcome(C, True, "disputed"),
            )
        )
    ),
)
def test_missing_is_not_removed_from_denominator(rows):
    verify_summary((D, A, C, B), rows, Summary(4, 1, 1, 1, 1, 1, False, "violation"))


@pytest.mark.parametrize(
    ("roster", "rows"),
    [
        (None, ()),
        ((), ()),
        ([A], ()),
        ((A,), None),
        ((A,), []),
        ((A, A), ()),
        (("bad",), ()),
        ((A,), (None,)),
        ((A,), (Outcome(B, False, "pending"),)),
        ((A,), (Outcome(A, False, "pending"),) * 2),
        ((A, B), (Outcome(A, True, "resolved"), Outcome(A, False, "pending"))),
        ((A,), (Outcome(A, 1, "resolved"),)),
        ((A,), (Outcome(A, True, "other"),)),
    ],
)
def test_invalid_summary_inputs(roster, rows):
    with pytest.raises(ValueError):
        summarize_closures(roster, rows)


@pytest.fixture(scope="module")
def batches():
    return trial.replay()


@pytest.mark.parametrize("index", [0, 1])
@pytest.mark.parametrize("condition", trial.CONDITIONS)
def test_full_replay(batches, index, condition):
    check(batches[index], condition, resolve_history, summarize_closures)
