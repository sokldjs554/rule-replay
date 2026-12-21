"""실습 36. 두 함수의 본문과 필요한 import를 작성하세요."""

from rule_replay.experiments.trace_comparison import CasePair, Comparison
from rule_replay.holdout.trace_scoring import Trial


def pair_cases(baseline: tuple[Trial, ...], candidate: tuple[Trial, ...]) -> tuple[CasePair, ...]:
    """비교 가능한 두 실행을 검증하고 사례별로 짝지어 반환한다."""
    raise NotImplementedError("실습 36-1")


def compare_runs(baseline: tuple[Trial, ...], candidate: tuple[Trial, ...]) -> Comparison:
    """사례별 완전 일치 변화와 관찰 가능한 위험 오판 변화를 집계한다."""
    raise NotImplementedError("실습 36-2")
