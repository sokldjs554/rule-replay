"""실습 13. compare_pairs의 본문만 직접 작성하세요."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Pair:
    family: str
    baseline: bool | None
    candidate: bool | None


@dataclass(frozen=True)
class PairedResult:
    both_pass: int
    improved: int
    regressed: int
    both_fail: int
    incomplete: int
    delta: float | None
    p_exact: float | None


def compare_pairs(rows: tuple[Pair, ...]) -> PairedResult:
    """한 분할의 2×2 집계와 통과율 차이, 양측 정확 McNemar 검정값을 반환하세요."""
    raise NotImplementedError("실습 13 · compare_pairs를 구현하세요.")
