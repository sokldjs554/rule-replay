"""실습 45 · 확대 응답과 실제 제공 버전을 대조한다."""

from rule_replay.experiments.contrast_inputs import Attempt, Audit, Contrast, Outcome


def classify_attempt(attempt: Attempt) -> Outcome:
    """한 요청의 전후 상태, 응답, 자동 복구 이력을 함께 판정하세요."""
    raise NotImplementedError("실습 45 · 확대 요청 판정")


def assess_contrast(row: Contrast) -> Audit:
    """공백 효과와 오류 주입 후 복구를 독립적으로 판정하세요."""
    raise NotImplementedError("실습 45 · 대조 실험 판정")
