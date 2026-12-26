"""응답 유실 후 재전달과 오래된 이관 증거를 검증한다."""

from dataclasses import replace
from unittest.mock import Mock

from handoff import audit_resolution, submit_handoff

from rule_replay.experiments.handoff_inputs import Notice, Resolution, ticket_for
from rule_replay.experiments.handoff_queue import temporary_queue
from rule_replay.experiments.handoff_trial import example


def test_retry_after_lost_ack_preserves_original_ticket():
    event = example()
    original = ticket_for(event)
    with temporary_queue() as queue:

        def lose_ack(ticket):
            queue.put(ticket)
            raise TimeoutError

        assert submit_handoff(event, lose_ack) == "unknown"
        assert queue.puts == 1
        assert queue.tickets() == (original,)
        assert submit_handoff(event, queue.put) == "duplicate"
        assert queue.puts == 2
        assert queue.tickets() == (original,)


def test_hold_with_stale_evidence_is_disputed_without_read():
    event = example()
    ticket = ticket_for(event)
    first = "1" if ticket.evidence[0] == "0" else "0"
    stale = replace(ticket, evidence=first + ticket.evidence[1:])
    read = Mock()

    result = audit_resolution(event, Notice(stale, "hold"), read)

    assert result == Resolution("disputed", "stale")
    read.assert_not_called()
