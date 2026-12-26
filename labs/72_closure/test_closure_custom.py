"""이관 재개 후 지연 수신과 사건 결과 누락을 검증한다."""

from unittest.mock import Mock

from closure import resolve_history, summarize_closures

from rule_replay.experiments.handoff_closure_inputs import (
    Finding,
    History,
    Outcome,
    Summary,
    Update,
)
from rule_replay.experiments.handoff_inputs import Notice, ticket_for
from rule_replay.experiments.handoff_trial import example


def test_reopened_then_delayed_duplicate():
    event = example()
    ticket = ticket_for(event)
    done = Update(1, Notice(ticket, "recorded"))
    reopened = Update(2, Notice(ticket, "hold"))
    history = History(event, 2, (done, reopened, done))
    read = Mock(side_effect=AssertionError("최신 보고가 보류이면 원장을 조회할 수 없습니다."))

    assert resolve_history(history, read) == Finding("pending", "hold")
    read.assert_not_called()


def test_missing_result_and_unsupported_claim():
    roster = ("a" * 64, "b" * 64)
    rows = (Outcome(roster[1], claimed=True, status="pending"),)

    assert summarize_closures(roster, rows) == Summary(2, 0, 1, 0, 1, 1, False, "violation")
