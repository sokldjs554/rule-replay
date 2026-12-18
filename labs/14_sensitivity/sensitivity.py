"""실습 14 · 한 분할에서 검토 기준에 따른 통과율 차이를 분석한다."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Effect:
    family: str
    final: int
    review_a: int
    review_b: int


@dataclass(frozen=True)
class Sensitivity:
    total: int
    delta: float | None
    lower: float | None
    upper: float | None
    min_changes: int | None


def analyze_sensitivity(rows: tuple[Effect, ...]) -> Sensitivity:
    """최종 차이, 가능한 범위, 우위를 없애는 최소 변경 건수를 반환한다."""
    raise NotImplementedError("실습 14 · 함수 본문을 작성하세요.")
