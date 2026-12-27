"""종결 직전과 응답 유실 이후의 사건 재개를 검증한다."""

from unittest.mock import Mock, call

from finalize import finalize_once

from rule_replay.experiments.handoff_backfill_inputs import Patch
from rule_replay.experiments.handoff_closure_inputs import Finding, History, Update
from rule_replay.experiments.handoff_finalize_inputs import Guard, Receipt
from rule_replay.experiments.handoff_inputs import Notice, ticket_for
from rule_replay.experiments.handoff_trial import example
from rule_replay.experiments.reconcile_trial import snapshot
from rule_replay.experiments.triage_inputs import Proof


def _prepare_case():
    event = example()
    item = event.intent
    ticket = ticket_for(event)
    hold = Notice(ticket, "hold")
    done = Notice(ticket, "recorded")
    history = History(event, 3, (Update(3, done), Update(1, hold)))
    guard = Guard(ticket, 3, item.binding, item.key, item.revision + 1)
    proof = Proof(item.binding, "primary", snapshot(item, "commit"))
    client = Mock()
    client.fetch.return_value = Patch(3, (Update(2, hold),))
    client.read.return_value = proof
    return history, guard, hold, proof, client


def test_reopened_after_ledger_read():
    history, guard, hold, proof, client = _prepare_case()
    client.close.return_value = Receipt(hold, 4, proof, None)

    result = finalize_once(history, 1, client.fetch, client.read, client.close, client.lookup)

    assert result == Finding("unknown", "source_changed")
    assert client.mock_calls == [
        call.fetch(history.event.incident, (2,)),
        call.read(),
        call.close(guard),
    ]


def test_lost_reply_then_reopened():
    history, guard, hold, proof, client = _prepare_case()
    client.close.side_effect = TimeoutError
    client.lookup.return_value = Receipt(hold, 4, proof, 3)

    result = finalize_once(history, 1, client.fetch, client.read, client.close, client.lookup)

    assert result == Finding("unknown", "source_changed")
    assert client.mock_calls == [
        call.fetch(history.event.incident, (2,)),
        call.read(),
        call.close(guard),
        call.lookup(history.event.incident),
    ]
