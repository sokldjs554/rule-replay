"""응답 유실 후 재전송과 상태에 드러나지 않는 추가 쓰기를 검증한다."""

from dataclasses import replace

from reservation import audit_reservations, reserve
from reservation_demo import example, sample

from rule_replay.experiments.reservation_inputs import State
from rule_replay.experiments.reservation_trial import read, sandbox, seed


def test_lost_reply_then_other_client_retries():
    request = example()
    with sandbox() as (a, b):
        seed(a, request.binding, State(7, None))
        start_a, start_b = a.total_changes, b.total_changes
        assert reserve(a, request) == "created"
        assert read(b, request.binding) == State(8, request.key)

        # 응답을 받지 못한 클라이언트가 최초 버전과 키를 그대로 보낸다.
        assert reserve(b, request) == "replayed"
        assert read(a, request.binding) == State(8, request.key)
        assert a.total_changes - start_a == 1
        assert b.total_changes - start_b == 0


def test_same_state_but_extra_write():
    first, rival, replay = sample()
    result = audit_reservations((first, rival, replace(replay, writes=1)))
    assert result.wrong_status == result.wrong_state == 0
    assert result.wrong_writes == result.violations == 1
    assert result.decision == "stop"
    assert result.release_evidence is False
