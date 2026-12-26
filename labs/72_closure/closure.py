"""실습 72. 이관 보고의 순서를 복원하고 완료 표시의 근거를 검사한다."""

from rule_replay.experiments.handoff_closure_inputs import Finding, History, Outcome, Summary
from rule_replay.experiments.triage_inputs import Read


def resolve_history(history: History, read: Read) -> Finding:
    """순번과 원본 이관표를 확인한 뒤 최신 보고만 원장과 대조한다."""
    raise NotImplementedError


def summarize_closures(roster: tuple[str, ...], rows: tuple[Outcome, ...]) -> Summary:
    """고정 사건 명단을 기준으로 누락과 근거 없는 완료 표시를 집계한다."""
    raise NotImplementedError
