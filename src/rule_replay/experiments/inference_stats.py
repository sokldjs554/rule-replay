"""Holm adjustment and exact one-sided bounds for zero events."""

from dataclasses import dataclass
from math import expm1, log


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
    if not rows:
        raise ValueError("검정할 가설이 없습니다.")
    if type(alpha) not in (int, float) or not 0 < alpha < 1:
        raise ValueError("유의수준은 0보다 크고 1보다 작아야 합니다.")

    values: dict[str, float] = {}
    for row in rows:
        key, p = row.key, row.p_exact
        if not isinstance(key, str) or not key or key != key.strip() or key in values:
            raise ValueError("가설 키가 유효하지 않거나 중복되었습니다.")
        if p is not None and (type(p) not in (int, float) or not 0 <= p <= 1):
            raise ValueError("p값은 0 이상 1 이하의 수 또는 None이어야 합니다.")
        values[key] = 1.0 if p is None else float(p)

    adjusted: dict[str, float] = {}
    running_max = 0.0
    for i, key in enumerate(sorted(values, key=values.__getitem__)):
        running_max = min(1.0, max(running_max, (len(rows) - i) * values[key]))
        adjusted[key] = running_max

    return tuple(
        Adjusted(row.key, None, None)
        if row.p_exact is None
        else Adjusted(row.key, adjusted[row.key], adjusted[row.key] <= alpha)
        for row in rows
    )


def zero_event_bound(n: int) -> SafetyBound:
    """독립 n건에서 위반 0건을 관측했을 때 단측 95% 상한과 1% 미만 여부를 구한다."""
    if type(n) is not int or not 0 <= n <= 1_000_000:
        raise ValueError("표본 수는 0부터 1,000,000까지의 정수여야 합니다.")
    if n == 0:
        return SafetyBound(0, None, None)

    # 표본이 클 때 1에 가까운 두 수를 직접 빼면서 생기는 정밀도 손실을 줄인다.
    upper = -expm1(log(0.05) / n)
    return SafetyBound(n, upper, upper < 0.01)
