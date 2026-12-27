"""이관표 변경 전후의 원장 판단과 두 저장소의 조회 순서를 검증한다."""

from dataclasses import replace
from unittest.mock import Mock, call

from snapshot import audit_snapshot

from rule_replay.experiments.handoff_closure_inputs import Finding
from rule_replay.experiments.handoff_finalize_inputs import Guard
from rule_replay.experiments.handoff_inputs import Notice, ticket_for
from rule_replay.experiments.handoff_snapshot_inputs import Head
from rule_replay.experiments.handoff_trial import example
from rule_replay.experiments.reconcile_trial import snapshot as state
from rule_replay.experiments.triage_inputs import Proof


def _closed_case():
    event = example()
    item = event.intent
    ticket = ticket_for(event)
    guard = Guard(ticket, 3, item.binding, item.key, item.revision + 1)
    closed = Head(1, Notice(ticket, "recorded"), 3, 3)
    proof = Proof(item.binding, "primary", state(item, "commit"))
    return item, guard, closed, proof


def _expected_calls(guard):
    return [
        call.head(guard.ticket.incident),
        call.order(guard.binding),
        call.head(guard.ticket.incident),
        call.order(guard.binding),
        call.head(guard.ticket.incident),
    ]


def test_marker_returns_but_ledger_has_changed():
    item, guard, closed, proof = _closed_case()
    restored = replace(closed, stamp=3)
    client = Mock()
    client.head.side_effect = [closed, restored, restored]
    client.order.side_effect = [proof, replace(proof, state=state(item, "old"))]

    result = audit_snapshot(guard, client.head, client.order)

    assert result == Finding("disputed", "ledger_changed")
    assert client.mock_calls == _expected_calls(guard)


def test_second_window_still_moving():
    _, guard, closed, proof = _closed_case()
    client = Mock()
    client.head.side_effect = [
        closed,
        replace(closed, stamp=2, closed_at=None),
        replace(closed, stamp=3),
    ]
    client.order.side_effect = [proof, proof]

    result = audit_snapshot(guard, client.head, client.order)

    assert result == Finding("unknown", "unstable")
    assert client.mock_calls == _expected_calls(guard)
