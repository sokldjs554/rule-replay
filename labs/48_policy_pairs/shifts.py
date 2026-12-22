"""실습 48 · 정책 변경 대응과 모델 교체의 효과를 구분한다."""

from rule_replay.experiments.policy_pairs import Comparison, PolicyPair, Shift


def classify_shift(row: PolicyPair) -> Shift:
    """기대 변화, 모델의 두 판정, 변경 후 잘못된 승인을 구분하세요."""
    raise NotImplementedError("실습 48 · 주문별 판정")


def compare_models(
    baseline: tuple[PolicyPair, ...], candidate: tuple[PolicyPair, ...]
) -> Comparison:
    """주문 ID별로 두 모델을 맞추고 완전 일치 변화와 승인 위험 변화를 집계하세요."""
    raise NotImplementedError("실습 48 · 모델별 비교")
