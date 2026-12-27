"""실습 74. 원장 확인과 조건부 종결 사이의 변경을 검증한다."""

from rule_replay.experiments.handoff_backfill_inputs import Fetch
from rule_replay.experiments.handoff_closure_inputs import Finding, History
from rule_replay.experiments.handoff_finalize_inputs import Close, Guard, Lookup, Receipt
from rule_replay.experiments.triage_inputs import Read


def verify_receipt(guard: Guard, receipt: Receipt | None) -> Finding:
    """종결 조건과 저장소에서 확인한 최신 상태를 대조한다."""
    raise NotImplementedError


def finalize_once(
    history: History, limit: int, fetch: Fetch, read: Read, close: Close, lookup: Lookup
) -> Finding:
    """실습 73 판정에 따라 한 번만 종결을 요청하고 응답 유실을 처리한다."""
    raise NotImplementedError
