"""Infer minimal sufficient repairs from blinded interventions."""

from dataclasses import dataclass
from itertools import combinations
from typing import Literal, get_args

Factor = Literal["retrieval", "model", "tool", "policy", "grader"]
Result = Literal["pass", "fail", "unknown"]
FACTORS: tuple[Factor, ...] = get_args(Factor)
PLAN = tuple(group for size in (0, 1, 2) for group in combinations(FACTORS, size))

Status = Literal["healthy", "single", "joint", "ambiguous", "unknown", "inconsistent"]


@dataclass(frozen=True)
class Probe:
    fixed: tuple[Factor, ...]
    result: Result


@dataclass(frozen=True)
class Diagnosis:
    status: Status
    candidates: tuple[tuple[Factor, ...], ...] = ()


def diagnose(probes: tuple[Probe, ...]) -> Diagnosis:
    """README의 검증 순서와 최소 교체 집합 규칙에 따라 후보를 반환한다."""
    results: dict[frozenset[Factor], Result] = {}
    for probe in probes:
        fixed = probe.fixed
        if not isinstance(fixed, tuple) or any(factor not in FACTORS for factor in fixed):
            raise ValueError("교체 조건은 등록된 요소의 튜플이어야 합니다.")
        key = frozenset(fixed)
        if len(key) != len(fixed) or key in results:
            raise ValueError("교체 요소 또는 실험 조건이 중복되었습니다.")
        if probe.result not in ("pass", "fail", "unknown"):
            raise ValueError("지원하지 않는 실험 결과입니다.")
        results[key] = probe.result

    plan = {frozenset(fixed): fixed for fixed in PLAN}
    if results.keys() != plan.keys():
        raise ValueError("실험 조건이 계획과 일치하지 않습니다.")

    passed = {key for key, result in results.items() if result == "pass"}
    failed = {key for key, result in results.items() if result == "fail"}
    if any(success < failure for success in passed for failure in failed):
        return Diagnosis("inconsistent")
    if "unknown" in results.values() or not passed:
        return Diagnosis("unknown")
    if frozenset() in passed:
        return Diagnosis("healthy")

    # 더 작은 성공 조건을 포함하는 조합만 제외하고 계획 순서를 유지한다.
    candidates = tuple(
        fixed
        for key, fixed in plan.items()
        if key in passed and not any(other < key for other in passed)
    )
    if len(candidates) > 1:
        return Diagnosis("ambiguous", candidates)
    if len(candidates[0]) == 1:
        return Diagnosis("single", candidates)
    return Diagnosis("joint", candidates)
