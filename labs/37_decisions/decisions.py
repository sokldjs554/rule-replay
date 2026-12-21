"""실습 37 · 같은 사례 안에서 개별 판단이 어떻게 달라졌는지 비교합니다."""

from rule_replay.experiments.decision_types import DecisionChange, DecisionSummary
from rule_replay.holdout.trace_scoring import Trial


def compare_decisions(
    baseline: tuple[Trial, ...], candidate: tuple[Trial, ...]
) -> tuple[DecisionChange, ...]:
    """두 입력을 검증하고 사례, 항목, 사건 번호 순으로 판단 변화를 반환하세요."""
    raise NotImplementedError("실습 37 · 판단별 비교")


def summarize_decisions(
    baseline: tuple[Trial, ...], candidate: tuple[Trial, ...]
) -> DecisionSummary:
    """관측 가능한 정오 변화와 위험 변화를 구분하고 미판정 수도 반환하세요."""
    raise NotImplementedError("실습 37 · 변화 집계")
