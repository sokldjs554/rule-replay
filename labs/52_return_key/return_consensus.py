"""실습 52 · 두 판본의 독립 검토 일치도와 최종 정답표."""

from rule_replay.holdout.return_key import Answer, Audit, Ruling, Vote


def audit_votes(rows: tuple[Vote, ...]) -> Audit:
    """판본별 유효 쌍, 일치 수, Cohen의 카파와 조정 대상을 집계한다."""
    raise NotImplementedError("실습 52-1")


def finalize_key(rows: tuple[Vote, ...], rulings: tuple[Ruling, ...]) -> tuple[Answer, ...]:
    """합의한 판정을 보존하고 모든 쟁점에 근거가 있는 조정을 한 번씩 적용한다."""
    raise NotImplementedError("실습 52-2")
