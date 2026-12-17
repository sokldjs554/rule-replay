"""Paired pass/fail results and a two-sided exact McNemar test per split."""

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
    """한 분할의 2×2 집계와 통과율 차이, 양측 정확 McNemar 검정값을 반환한다."""
    from math import comb

    seen: set[str] = set()
    both_pass = improved = regressed = both_fail = incomplete = 0
    for row in rows:
        if not isinstance(row.family, str):
            raise ValueError("주문군 ID는 문자열이어야 합니다.")
        family = row.family.strip()
        if not family or family in seen:
            raise ValueError("주문군 ID가 비어 있거나 중복됐습니다.")
        seen.add(family)

        for value in (row.baseline, row.candidate):
            if value is not None and not isinstance(value, bool):
                raise ValueError("실행 결과는 True, False, None만 허용합니다.")

        if row.baseline is None or row.candidate is None:
            incomplete += 1
        elif row.baseline and row.candidate:
            both_pass += 1
        elif row.candidate:
            improved += 1
        elif row.baseline:
            regressed += 1
        else:
            both_fail += 1

    complete = both_pass + improved + regressed + both_fail
    if not complete:
        return PairedResult(0, 0, 0, 0, incomplete, None, None)

    delta = (improved - regressed) / complete
    discordant = improved + regressed
    k = min(improved, regressed)
    tail = sum(comb(discordant, i) for i in range(k + 1))
    p_exact = min(1.0, 2 * tail / 2**discordant)
    return PairedResult(both_pass, improved, regressed, both_fail, incomplete, delta, p_exact)
