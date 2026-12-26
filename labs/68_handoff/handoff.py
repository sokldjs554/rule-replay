"""실습 68. 중복 이관과 근거 없는 완료 처리를 방지한다."""

from rule_replay.experiments.handoff_inputs import Delivery, Event, Notice, Put, Resolution
from rule_replay.experiments.triage_inputs import Read


def submit_handoff(event: Event, put: Put) -> Delivery:
    """이관표를 한 번 전달하고 원본과 저장 응답을 비교하세요."""
    raise NotImplementedError("실습 68 · submit_handoff")


def audit_resolution(event: Event, notice: Notice | None, read: Read) -> Resolution:
    """담당자 응답의 대상과 근거를 검증하고 필요한 경우만 원장을 조회하세요."""
    raise NotImplementedError("실습 68 · audit_resolution")
