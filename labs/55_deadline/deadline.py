"""실습 55 · 기한 비교식이 모델과 정책 대조 결과에 미친 영향을 구분한다."""

from rule_replay.experiments.deadline_inputs import Effect, Observation, Report


def measure_effect(row: Observation) -> Effect:
    """기한 구간, 정오 변화, 가려진 회귀 및 새 오승인을 판별한다."""
    raise NotImplementedError("실습 55-1 · 한 판정의 효과 분석")


def audit_deadlines(rows: tuple[Observation, ...]) -> Report:
    """기존 감사 결과를 보존하고, 판본과 구간을 나눠 후속 실험 여부를 정한다."""
    raise NotImplementedError("실습 55-2 · 구간별 집계와 추가 위험 확인")
