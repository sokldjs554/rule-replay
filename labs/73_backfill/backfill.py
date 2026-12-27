"""실습 73. 누락된 보고만 요청하고 원본의 최신 순번을 다시 확인한다."""

from rule_replay.experiments.handoff_backfill_inputs import Fetch
from rule_replay.experiments.handoff_closure_inputs import Finding, History
from rule_replay.experiments.triage_inputs import Read


def missing_sequences(history: History, limit: int) -> tuple[int, ...] | None:
    """조회 가능한 누락 순번을 오름차순으로 반환한다. 부분 조회는 금지한다."""
    raise NotImplementedError


def restore_gap(history: History, limit: int, fetch: Fetch, read: Read) -> Finding:
    """실습 72 판정에서 누락만 한 번 보완하고 최신 보고와 원장을 대조한다."""
    raise NotImplementedError
