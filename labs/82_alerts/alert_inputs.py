"""실습 82의 입력 예시와 서비스 공통 자료형."""

from rule_replay.release.alert_inputs import Failure, Plan

__all__ = ["EXAMPLES", "Failure", "Plan"]

EXAMPLES = (
    Failure(1, 429, 7),
    Failure(3, 503),
    Failure(4, 429, 2),
    Failure(1, 403),
    Failure(1, None),
    Failure(1, 200),
)
