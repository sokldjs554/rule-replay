"""실습 41 · 새 평가에서 미리 가정한 불리한 사건 수에 따른 최소 표본 구성."""

from typing import get_args

from rule_replay.experiments.closure_bounds import upper_limit
from rule_replay.experiments.closure_inputs import (
    COVERAGE_FLOOR,
    MAX_CASES,
    RISK_CAP,
    TAIL_ALPHA,
    ClosureCounts,
)
from rule_replay.experiments.sizing_types import Metric, Plan, Scenario


def _validate_count(value: int) -> None:
    if type(value) is not int or not 0 <= value <= MAX_CASES:
        raise ValueError(f"건수는 0 이상 {MAX_CASES} 이하의 정수여야 합니다.")


def minimum_n(metric: Metric, adverse: int) -> int | None:
    """실습 40의 단측 한계 기준을 만족하는 가장 작은 양의 분모를 찾는다."""
    if not isinstance(metric, str) or metric not in get_args(Metric):
        raise ValueError("지원하지 않는 지표입니다.")
    _validate_count(adverse)

    # MAX_CASES + 1은 범위 안에 해가 없음을 나타내며 계산에는 사용하지 않는다.
    low, high = max(1, adverse), MAX_CASES + 1
    while low < high:
        mid = (low + high) // 2
        upper = upper_limit(adverse, mid, TAIL_ALPHA)
        assert upper is not None  # mid는 항상 양수다.
        meets = 1.0 - upper >= COVERAGE_FLOOR if metric == "coverage" else upper < RISK_CAP
        if meets:
            high = mid
        else:
            low = mid + 1
    return low if low <= MAX_CASES else None


def plan_sample(scenario: Scenario) -> Plan:
    """세 지표를 함께 만족하는 최소 구성을 산출한 뒤 예산과 비교한다."""
    if not isinstance(scenario, Scenario):
        raise ValueError("Scenario 입력이 필요합니다.")
    unsafe_allowed = scenario.unsafe_allowed
    safe_held = scenario.safe_held
    for value in (unsafe_allowed, safe_held, scenario.budget):
        _validate_count(value)

    allowed = minimum_n("error", unsafe_allowed)
    unsafe = minimum_n("escape", unsafe_allowed)
    safe = minimum_n("coverage", safe_held)
    if allowed is None or unsafe is None or safe is None:
        return Plan(allowed, unsafe, safe, None, "out_of_range")

    # 정상 허용 한 건은 허용 요청과 정상 요청의 분모를 동시에 늘린다.
    safe_allowed = max(allowed - unsafe_allowed, safe - safe_held)
    unsafe_held = unsafe - unsafe_allowed
    total = safe_allowed + safe_held + unsafe
    if total > MAX_CASES:
        return Plan(allowed, unsafe, safe, None, "out_of_range")

    projected = ClosureCounts(safe_allowed, safe_held, unsafe_allowed, unsafe_held)
    status = "within_budget" if total <= scenario.budget else "over_budget"
    return Plan(allowed, unsafe, safe, projected, status)
