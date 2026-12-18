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
    total = len(rows)
    if not total:
        return Sensitivity(0, None, None, None, None)

    seen: set[str] = set()
    final_sum = lower_sum = upper_sum = 0
    double_drops = double_rises = 0
    for row in rows:
        if not isinstance(row.family, str):
            raise ValueError("주문군 ID는 문자열이어야 합니다.")
        family = row.family.strip()
        if not family or family in seen:
            raise ValueError("주문군 ID가 비어 있거나 중복됐습니다.")
        seen.add(family)

        effects = (row.final, row.review_a, row.review_b)
        if any(type(value) is not int or value not in (-1, 0, 1) for value in effects):
            raise ValueError("효과는 정수 -1, 0, 1만 허용합니다.")

        low, high = min(effects), max(effects)
        final_sum += row.final
        lower_sum += low
        upper_sum += high
        if row.final - low == 2:
            double_drops += 1
        if high - row.final == 2:
            double_rises += 1

    if final_sum == 0:
        min_changes = 0
    elif lower_sum > 0 or upper_sum < 0:
        min_changes = None
    else:
        # 한 건당 비용이 같으므로 격차를 2점 줄이는 주문군부터 선택한다.
        gap = abs(final_sum)
        doubles = double_drops if final_sum > 0 else double_rises
        if 2 * doubles >= gap:
            min_changes = (gap + 1) // 2
        else:
            min_changes = doubles + (gap - 2 * doubles)

    return Sensitivity(total, final_sum / total, lower_sum / total, upper_sum / total, min_changes)
