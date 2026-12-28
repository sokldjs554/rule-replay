"""다른 요청의 장애 신호와 복구 저장 직후의 응답 유실을 검증한다."""

from dataclasses import replace
from unittest.mock import Mock

from containment import recover_once

from rule_replay.experiments.handoff_containment_inputs import Attempt, Plan, Undo
from rule_replay.experiments.handoff_containment_trial import example


def test_foreign_alarm_cannot_undo_current_route():
    review = example()
    other_id = "a" * 64
    assert other_id != review.ticket.operation
    alarm = replace(review.samples[0], operation=other_id, slot=9, critical=True)
    mixed = replace(review, samples=review.samples + (alarm,))
    restore = Mock()

    assert recover_once(mixed, restore) == Attempt(Plan("review", "scope"), "skipped")
    restore.assert_not_called()


def test_reply_lost_after_restore():
    review = example()
    current = review.view.current
    stored = current

    def commit_then_timeout(undo):
        nonlocal stored
        assert undo.expected == stored
        stored = replace(stored, generation=2, revision=3, percent=0)
        raise TimeoutError

    restore = Mock(side_effect=commit_then_timeout)
    result = recover_once(review, restore)

    assert result == Attempt(Plan("restore", "degraded", 8), "unknown")
    assert stored == replace(current, generation=2, revision=3, percent=0)
    restore.assert_called_once_with(Undo(review.ticket, current))
