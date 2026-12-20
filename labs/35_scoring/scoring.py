"""실습 35. 두 함수의 본문을 작성하세요."""

from rule_replay.holdout.trace_scoring import Finding, Score, Trial, validate


def compare_fields(rows: tuple[Trial, ...]) -> tuple[Finding, ...]:
    """각 항목의 일치 여부, 위험한 오판, 누락·오탐 번호를 판정한다."""
    validate(rows)
    raise NotImplementedError("실습 35-1")


def score(rows: tuple[Trial, ...]) -> Score:
    """항목과 사례를 서로 다른 단위로 집계한다."""
    raise NotImplementedError("실습 35-2")
