"""실습 60 · 새로운 주문과 새로운 수치 조건에서 개선 효과를 구분한다."""

from rule_replay.experiments.residual_inputs import Trial
from rule_replay.experiments.retest_inputs import Delta, Retest
from rule_replay.holdout.retry_pool import Profile


def score_windows(rows: tuple[Trial, ...]) -> Delta:
    """한 정책 판본에서 주문별 변화와 조건별 동일 가중 평균을 구한다."""
    raise NotImplementedError("실습 60-1 · score_windows")


def assess_retest(history: tuple[Profile, ...], rows: tuple[Trial, ...]) -> Retest:
    """두 판본에서 과거 노출 여부를 구분하고 안전 우선순위에 따라 판정한다."""
    raise NotImplementedError("실습 60-2 · assess_retest")
