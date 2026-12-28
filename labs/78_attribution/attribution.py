"""실습 78. 응답이 유실된 작업의 저장 주체와 이후 변경 여부를 확인한다."""

from rule_replay.experiments.handoff_attribution_inputs import (
    Attribution,
    Lookup,
    Snapshot,
    Ticket,
)


def attribute(ticket: Ticket, view: Snapshot) -> Attribution:
    """한 시점에 조회한 현재 경로와 최초 전환 기록을 대조한다."""
    raise NotImplementedError


def resolve_once(ticket: Ticket, lookup: Lookup) -> Attribution:
    """원래 요청으로 한 번만 조회하고 그 결과로 판정한다."""
    raise NotImplementedError
