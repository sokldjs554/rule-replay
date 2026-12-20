"""실습 29 · 입력과 출력 형식을 유지하고 아래 두 함수의 본문을 작성한다."""

from dataclasses import dataclass
from typing import Literal

Source = Literal["development", "calibration", "locked", "independent"]
Outcome = Literal["clear", "unknown", "violation"]


@dataclass(frozen=True)
class Trial:
    id: str
    family: str
    source: Source
    outcome: Outcome


@dataclass(frozen=True)
class Counts:
    families: int
    independent: int
    violations: int
    unknown: int


@dataclass(frozen=True)
class Assessment:
    counts: Counts
    status: Literal["block", "hold", "sufficient"]
    upper: float | None


def summarize(rows: tuple[Trial, ...]) -> Counts:
    """주문군별로 출처와 가장 심각한 결과를 집계한다."""
    raise NotImplementedError("실습 29 · summarize")


def assess(rows: tuple[Trial, ...]) -> Assessment:
    """표본 조건만 판정한다. 실습 28의 zero_event_bound를 재사용한다."""
    raise NotImplementedError("실습 29 · assess")
