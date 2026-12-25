"""실습 66. 접수를 다시 보내지 않고 시간 초과 사례를 재확인한다."""

from rule_replay.experiments.deferred_inputs import Plan, Read, Result, Ticket


def plan_check(ticket: Ticket, elapsed_ms: int) -> Plan:
    """현재 호출을 건너뛸지, 기다릴지, 조회할지, 만료할지 정하세요."""
    raise NotImplementedError("실습 66 · plan_check")


def verify_later(ticket: Ticket, elapsed_ms: int, read: Read) -> Result:
    """필요한 경우에만 한 번 조회하고 근거를 검증해 결과를 반환하세요."""
    raise NotImplementedError("실습 66 · verify_later")
