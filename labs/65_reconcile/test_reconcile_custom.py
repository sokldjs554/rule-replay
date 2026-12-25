"""재시도 응답과 실제 접수 결과가 엇갈리는 경우를 검증한다."""

from unittest.mock import Mock, call

from reconcile import recover

from rule_replay.experiments.reconcile_inputs import Decision
from rule_replay.experiments.reconcile_trial import example
from rule_replay.experiments.reservation_inputs import State


def test_second_lost_reply_confirmed_by_ledger():
    request = example()
    client = Mock()
    client.probe.side_effect = [State(7, None), State(8, request.key)]
    client.retry.side_effect = TimeoutError

    assert recover(request, client.probe, client.retry) == Decision("confirm", "matched")
    assert client.mock_calls == [call.probe(), call.retry(), call.probe()]


def test_retry_returns_normally_but_rival_won():
    request = example()
    client = Mock()
    client.probe.side_effect = [State(7, None), State(8, "f" * 64)]
    client.retry.return_value = None

    assert recover(request, client.probe, client.retry) == Decision("review", "occupied")
    assert client.mock_calls == [call.probe(), call.retry(), call.probe()]
