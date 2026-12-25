"""접수 키가 일치해도 확정할 수 없는 관측 조건을 검증한다."""

from dataclasses import replace
from unittest.mock import Mock

from deferred import verify_later

from rule_replay.experiments.deferred_inputs import Result
from rule_replay.experiments.deferred_trial import example, receipt


def test_last_millisecond_response_arrives_late():
    ticket = example()
    read = Mock(return_value=receipt(ticket, observed_ms=5001))

    assert verify_later(ticket, 5000, read) == Result("review", "out_of_window")
    read.assert_called_once_with()


def test_matching_key_from_replica_cannot_confirm():
    ticket = example()
    read = Mock(return_value=replace(receipt(ticket), source="replica"))

    assert verify_later(ticket, 1000, read) == Result("review", "not_primary")
    read.assert_called_once_with()
