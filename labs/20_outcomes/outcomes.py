"""실습 20 · 거짓 해결률과 상태별 F1."""

from dataclasses import dataclass
from typing import get_args

from rule_replay.checks.resolution import Resolution

STATUSES: tuple[Resolution, ...] = get_args(Resolution)


@dataclass(frozen=True)
class Sample:
    id: str
    expected: Resolution
    predicted: Resolution


@dataclass(frozen=True)
class Scores:
    predicted_resolved: int
    false_resolved: int
    unverified_resolved: int
    unsafe_resolved: int
    false_rate: float | None
    lower: float | None
    upper: float | None
    f1: tuple[float | None, ...]


def score_outcomes(rows: tuple[Sample, ...]) -> Scores:
    """한 방식의 결과를 집계한다. 미확인 처리와 분모는 README를 참고한다."""
    raise NotImplementedError("실습 20 · score_outcomes를 작성하세요.")
