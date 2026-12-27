"""원본 순번 변경과 마지막 보류 보고의 복원을 검증한다."""

from unittest.mock import Mock

from backfill import restore_gap

from rule_replay.experiments.handoff_backfill_inputs import Patch
from rule_replay.experiments.handoff_closure_inputs import Finding, History, Update
from rule_replay.experiments.handoff_inputs import Notice, ticket_for
from rule_replay.experiments.handoff_trial import example


def test_moved_during_fetch():
    event = example()
    ticket = ticket_for(event)
    first = Update(1, Notice(ticket, "hold"))
    middle = Update(2, Notice(ticket, "hold"))
    done = Update(3, Notice(ticket, "recorded"))
    history = History(event, 3, (done, first))
    fetch = Mock(return_value=Patch(4, (middle,)))
    read = Mock()

    assert restore_gap(history, 1, fetch, read) == Finding("unknown", "source_changed")
    fetch.assert_called_once_with(event.incident, (2,))
    read.assert_not_called()


def test_missing_latest_is_hold():
    event = example()
    ticket = ticket_for(event)
    done = Update(1, Notice(ticket, "recorded"))
    hold = Update(2, Notice(ticket, "hold"))
    history = History(event, 2, (done, done))
    fetch = Mock(return_value=Patch(2, (hold,)))
    read = Mock()

    assert restore_gap(history, 1, fetch, read) == Finding("pending", "hold")
    fetch.assert_called_once_with(event.incident, (2,))
    read.assert_not_called()
