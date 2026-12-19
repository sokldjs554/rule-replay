"""실습 22 · 검색 보류 기준별 정확도와 판정 가능 비율."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Sample:
    case_id: str
    repeat: int
    margin: int
    correct: bool


@dataclass(frozen=True)
class Point:
    cutoff: int
    answered: int
    correct: int
    wrong: int
    abstained: int
    coverage: float
    accuracy: float | None
    failure_rate: float


def build_curve(rows: tuple[Sample, ...]) -> tuple[Point, ...]:
    """한 모델의 보류 기준별 집계. 경계와 분모는 README를 따른다."""
    raise NotImplementedError("labs/22_selective/selective.py의 build_curve를 작성해 주세요.")
