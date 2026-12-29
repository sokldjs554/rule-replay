"""응답 유실 시 판정 우선순위와 서버 대기 시간의 경계를 확인한다."""

from alert_inputs import Failure, Plan
from alert_policy import decide


def test_last_attempt_without_response():
    assert decide(Failure(4, None)) == Plan("review")


def test_retry_after_boundary():
    assert decide(Failure(2, 503, 60)) == Plan("retry", 60)
    assert decide(Failure(2, 503, 61)) == Plan("stop")
