"""실습 82 · 실패한 알림의 재시도 정책. README의 순서를 따른다."""

from alert_inputs import Failure, Plan


def decide(failure: Failure) -> Plan:
    """입력을 검증하고 재시도, 중단, 수동 확인 중 하나를 반환한다."""
    raise NotImplementedError("실습 82 · decide를 구현하세요.")
