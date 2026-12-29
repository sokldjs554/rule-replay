"""알림 전송 실패 시 수신 불확실성과 재시도 가능 여부를 구분한다."""

from rule_replay.release.alert_inputs import Failure, Plan


def decide(failure: Failure) -> Plan:
    """입력을 검증하고 재시도, 중단, 수동 확인 중 하나를 반환한다."""
    if not isinstance(failure, Failure):
        raise ValueError("알림 전송 실패 기록이 필요합니다.")

    attempt = failure.attempt
    status = failure.status
    retry_after = failure.retry_after
    if type(attempt) is not int or not 1 <= attempt <= 4:
        raise ValueError("시도 번호는 1~4의 정수여야 합니다.")
    if status is not None and (type(status) is not int or not 100 <= status <= 599):
        raise ValueError("HTTP 상태 코드는 100~599의 정수여야 합니다.")
    if retry_after is not None:
        if status is None:
            raise ValueError("응답이 없으면 Retry-After를 지정할 수 없습니다.")
        if type(retry_after) is not int or retry_after < 0:
            raise ValueError("대기 시간은 0 이상의 정수여야 합니다.")

    # 실패 기록에 포함된 2xx도 수신이 확정되지 않아 자동 재발송하지 않는다.
    if status is None or 200 <= status < 300:
        return Plan("review")
    if status not in (429, 503) or attempt == 4:
        return Plan("stop")
    if retry_after is not None and retry_after > 60:
        return Plan("stop")

    return Plan("retry", max(2**attempt, retry_after or 0))
