"""실습 28. 입력과 출력 형식은 유지하고 두 함수의 본문을 구현한다."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Hypothesis:
    key: str
    p_exact: float | None


@dataclass(frozen=True)
class Adjusted:
    key: str
    p_adjusted: float | None
    reject: bool | None


@dataclass(frozen=True)
class SafetyBound:
    n: int
    upper: float | None
    below_one_percent: bool | None


def holm(rows: tuple[Hypothesis, ...], alpha: float = 0.05) -> tuple[Adjusted, ...]:
    """전체 가설을 함께 보정한다. 결측 자리와 원래 순서를 유지한다."""
    raise NotImplementedError("실습 28 · holm")


def zero_event_bound(n: int) -> SafetyBound:
    """독립 n건에서 위반 0건을 관측했을 때 단측 95% 상한과 1% 미만 여부를 구한다."""
    raise NotImplementedError("실습 28 · zero_event_bound")
