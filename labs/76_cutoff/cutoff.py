"""실습 76. 이관 사건 전체의 종결 근거를 하나의 심사 시각에 맞춰 검증한다."""

from rule_replay.experiments.handoff_cutoff_inputs import Coverage, Pair, Scan, Span
from rule_replay.experiments.handoff_finalize_inputs import Guard


def certify_span(guard: Guard, first: Scan | None, last: Scan | None) -> Span:
    """두 차례 조회로 종결을 입증할 수 있는 정수 시각 범위를 구한다."""
    raise NotImplementedError


def audit_cutoff(guards: tuple[Guard, ...], rows: tuple[Pair, ...], cutoff: int) -> Coverage:
    """사건별 심사 결과를 명단 순으로 반환하고 전체 공통 구간을 구한다."""
    raise NotImplementedError
