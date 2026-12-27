"""Public contract for lab 75. Supplied histories and expectations only."""

from dataclasses import replace
from unittest.mock import Mock, call

import pytest
from snapshot import audit_snapshot, judge_window

from rule_replay.experiments import handoff_snapshot_trial as trial
from rule_replay.experiments.handoff_closure_inputs import Finding
from rule_replay.experiments.handoff_finalize_inputs import Guard
from rule_replay.experiments.handoff_inputs import Notice, ticket_for
from rule_replay.experiments.handoff_snapshot_inputs import Head
from rule_replay.experiments.handoff_trial import example
from rule_replay.experiments.reconcile_trial import snapshot as state
from rule_replay.experiments.triage_inputs import Proof

EVENT = example()
ITEM = EVENT.intent
TICKET = ticket_for(EVENT)
GUARD = Guard(TICKET, 3, ITEM.binding, ITEM.key, ITEM.revision + 1)
CLOSED = Head(1, Notice(TICKET, "recorded"), 3, 3)
OPEN = replace(CLOSED, closed_at=None)
NEXT = replace(CLOSED, stamp=2)
OTHER = replace(CLOSED, latest=Notice(replace(TICKET, incident="f" * 64), "recorded"))
STALE = replace(CLOSED, latest=Notice(replace(TICKET, evidence="a" * 64), "recorded"))
PROOF = Proof(ITEM.binding, "primary", state(ITEM, "commit"))
REPLICA = replace(PROOF, source="replica")
WRONG = replace(PROOF, binding="b" * 64)
H = call.head(TICKET.incident)
P = call.order(ITEM.binding)
CALLS = [H, P, H, P, H]


@pytest.mark.parametrize(
    "head,proof,status,reason",
    [
        (CLOSED, PROOF, "resolved", "closed"),
        (OPEN, PROOF, "pending", "open"),
        (replace(CLOSED, closed_at=2), PROOF, "disputed", "stale_marker"),
        (replace(CLOSED, through=4), PROOF, "unknown", "source_changed"),
        (replace(CLOSED, latest=Notice(TICKET, "hold")), PROOF, "disputed", "conflict"),
        (OPEN, replace(PROOF, state=None), "disputed", "ledger_changed"),
        (CLOSED, replace(PROOF, state=state(ITEM, "rival")), "disputed", "ledger_changed"),
        (CLOSED, replace(PROOF, state=state(ITEM, "old")), "disputed", "ledger_changed"),
        (CLOSED, REPLICA, "disputed", "not_primary"),
        (CLOSED, WRONG, "disputed", "wrong_order"),
    ],
)
def test_steady(head, proof, status, reason):
    assert judge_window(GUARD, head, proof, replace(head)) == Finding(status, reason)


@pytest.mark.parametrize(
    "a,p,b,status,reason",
    [
        (OTHER, PROOF, CLOSED, "disputed", "wrong_ticket"),
        (STALE, REPLICA, OTHER, "disputed", "wrong_ticket"),
        (STALE, PROOF, NEXT, "disputed", "stale"),
        (CLOSED, WRONG, STALE, "disputed", "stale"),
        (NEXT, replace(WRONG, source="replica"), CLOSED, "disputed", "not_primary"),
        (CLOSED, WRONG, NEXT, "disputed", "wrong_order"),
        (NEXT, PROOF, CLOSED, "disputed", "rewind"),
        (CLOSED, PROOF, replace(NEXT, through=2), "disputed", "rewind"),
        (CLOSED, PROOF, replace(CLOSED, through=2), "disputed", "rewind"),
        (CLOSED, PROOF, OPEN, "disputed", "inconsistent"),
        (OPEN, PROOF, replace(OPEN, through=4), "disputed", "inconsistent"),
        (
            CLOSED,
            PROOF,
            replace(CLOSED, latest=Notice(TICKET, "hold")),
            "disputed",
            "inconsistent",
        ),
        (CLOSED, PROOF, replace(CLOSED, stamp=3), "unknown", "unstable"),
        (CLOSED, replace(PROOF, state=None), replace(NEXT, through=4), "unknown", "unstable"),
    ],
)
def test_window_precedence(a, p, b, status, reason):
    assert judge_window(GUARD, a, p, b) == Finding(status, reason)
    if reason != "unstable":
        io = Mock()
        io.head.side_effect = [a, b]
        io.order.return_value = p
        assert audit_snapshot(GUARD, io.head, io.order) == Finding(status, reason)
        assert io.mock_calls == CALLS[:3]


@pytest.mark.parametrize(
    "pos,bad",
    [
        (0, None),
        (0, replace(GUARD, through=True)),
        (1, None),
        (1, replace(CLOSED, stamp=0)),
        (1, replace(CLOSED, stamp=True)),
        (2, None),
        (2, replace(PROOF, binding="")),
        (3, None),
        (3, replace(CLOSED, through=-1)),
        (3, replace(CLOSED, closed_at=False)),
        (3, replace(CLOSED, latest=None)),
    ],
)
def test_shape_before_semantics(pos, bad):
    args = [GUARD, OTHER, REPLICA, CLOSED]
    args[pos] = bad
    with pytest.raises(ValueError):
        judge_window(*args)


@pytest.mark.parametrize(
    "seq,expected",
    [
        ([CLOSED, PROOF, CLOSED], Finding("resolved", "closed")),
        ([OPEN, PROOF, OPEN], Finding("pending", "open")),
        ([CLOSED, replace(PROOF, state=None), CLOSED], Finding("disputed", "ledger_changed")),
        ([OPEN, PROOF, NEXT, PROOF, NEXT], Finding("resolved", "closed")),
        ([OPEN, PROOF, NEXT, REPLICA, NEXT], Finding("disputed", "not_primary")),
        ([OPEN, PROOF, NEXT, PROOF, CLOSED], Finding("disputed", "rewind")),
        (
            [replace(OPEN, through=4), PROOF, replace(OPEN, through=4)],
            Finding("unknown", "source_changed"),
        ),
    ],
)
def test_read_protocol(seq, expected):
    io = Mock()
    io.head.side_effect = seq[::2]
    io.order.side_effect = seq[1::2]
    assert audit_snapshot(GUARD, io.head, io.order) == expected
    assert io.mock_calls == CALLS[: len(seq)]


@pytest.mark.parametrize("pos", range(5))
@pytest.mark.parametrize(
    "value,reason",
    [
        (None, "unavailable"),
        (TimeoutError(), "timeout"),
        (BlockingIOError(), "locked"),
        (object(), "invalid"),
        (RuntimeError("unexpected"), "propagate"),
    ],
)
def test_stop_at_first_failed_read(pos, value, reason):
    seq = [OPEN, PROOF, NEXT, PROOF, NEXT]
    seq[pos] = value
    io = Mock()
    io.head.side_effect = seq[::2]
    io.order.side_effect = seq[1::2]
    if reason == "invalid":
        with pytest.raises(ValueError):
            audit_snapshot(GUARD, io.head, io.order)
    elif reason == "propagate":
        with pytest.raises(RuntimeError) as caught:
            audit_snapshot(GUARD, io.head, io.order)
        assert caught.value is value
    else:
        assert audit_snapshot(GUARD, io.head, io.order) == Finding("unknown", reason)
    assert io.mock_calls == CALLS[: pos + 1]


@pytest.mark.parametrize("pos", range(3))
def test_validate_before_io(pos):
    io = Mock()
    args = [GUARD, io.head, io.order]
    args[pos] = None
    with pytest.raises(ValueError):
        audit_snapshot(*args)
    assert not io.mock_calls


def test_all_recorded_groups():
    for batch in trial.replay():
        for name in batch.groups:
            summary, decision = trial.check(batch, name, audit_snapshot)
            assert summary.cases == len(batch.source.roster)
            assert summary.unsupported == (
                batch.source.orders if name in ("aba", "busy", "stale") else 0
            )
            assert decision.status == ("block" if summary.unsupported else "hold")
