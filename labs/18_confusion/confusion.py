"""실습 18 · 판정별 혼동행렬과 macro F1."""

from dataclasses import dataclass
from typing import get_args

from rule_replay.verdict.classify import Kind

LABELS: tuple[Kind, ...] = get_args(Kind)


@dataclass(frozen=True)
class Sample:
    id: str
    expected: Kind
    predicted: Kind


@dataclass(frozen=True)
class Metrics:
    matrix: tuple[tuple[int, ...], ...]
    f1: tuple[float | None, ...]
    macro_f1: float | None
    intended: int
    false_blocks: int
    false_block_rate: float | None


def score_verdicts(rows: tuple[Sample, ...]) -> Metrics:
    """한 판정 방식의 결과를 집계한다. 행과 열의 순서 및 분모는 README 참고."""
    raise NotImplementedError("실습 18 · score_verdicts를 작성하세요.")
