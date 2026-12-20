"""실습 34. 독립 검토표의 필드별 불일치와 보류를 찾아 정답표를 구성한다."""

from rule_replay.holdout.trace_key import Cell, Issue, Ruling, Votes


def audit_labels(rows: tuple[Votes, ...]) -> tuple[Issue, ...]:
    """입력 구조와 값의 유효성을 검사하고 조정이 필요한 항목만 반환한다."""
    raise NotImplementedError("실습 34-1")


def build_key(rows: tuple[Votes, ...], rulings: tuple[Ruling, ...]) -> tuple[Cell, ...]:
    """두 사람이 동의한 값은 보존하고 모든 미해결 항목에만 조정 결과를 적용한다."""
    raise NotImplementedError("실습 34-2")
