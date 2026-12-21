"""실습 42 · 독립적인 무작위 표본에서 두 집단의 최소 수량 확보하기."""

from rule_replay.experiments.closure_inputs import MAX_CASES, binomial_cdf
from rule_replay.experiments.collection_types import TARGET_TOL, CollectionPlan, Quota, Study


def _validate_count(value: int) -> None:
    if type(value) is not int or not 0 <= value <= MAX_CASES:
        raise ValueError(f"건수는 0 이상 {MAX_CASES} 이하의 정수여야 합니다.")


def _validate_rate(rate: float) -> None:
    if type(rate) not in (int, float) or not 0 <= rate <= 1:
        raise ValueError("위험 비율은 0 이상 1 이하의 수여야 합니다.")


def collection_probability(n: int, quota: Quota, unsafe_rate: float) -> float:
    """위험 건수가 quota.unsafe 이상 n - quota.safe 이하일 확률을 계산한다."""
    if not isinstance(quota, Quota):
        raise ValueError("Quota 입력이 필요합니다.")
    for count in (n, quota.safe, quota.unsafe):
        _validate_count(count)
    _validate_rate(unsafe_rate)

    if quota.safe + quota.unsafe > n:
        return 0.0
    if quota.safe == quota.unsafe == 0:
        return 1.0
    if unsafe_rate == 0:
        return float(quota.unsafe == 0)
    if unsafe_rate == 1:
        return float(quota.safe == 0)

    low, high, p = quota.unsafe, n - quota.safe, unsafe_rate
    # 구간이 평균보다 오른쪽이면 정상 건수로 바꿔 1에 가까운 두 값의 차감 오차를 줄인다.
    # 1-p를 먼저 계산하면 매우 작은 p가 사라진다. 로그 항만 교환한다.
    complement = low > n * p
    if complement:
        low, high = quota.safe, n - quota.unsafe
    upper = binomial_cdf(high, n, p, complement=complement)
    lower = binomial_cdf(low - 1, n, p, complement=complement) if low else 0.0
    return max(0.0, min(1.0, upper - lower))


def plan_collection(study: Study) -> CollectionPlan:
    """위험 비율 양 끝점에서 모두 목표를 만족하는 최소 수집량을 구한다."""
    if not isinstance(study, Study):
        raise ValueError("Study 입력이 필요합니다.")
    _validate_rate(study.low)
    _validate_rate(study.high)
    if study.low > study.high:
        raise ValueError("위험 비율의 하한이 상한보다 큽니다.")
    if type(study.target_pct) is not int or not 1 <= study.target_pct <= 99:
        raise ValueError("목표 백분율은 1부터 99까지의 정수여야 합니다.")

    quota = study.quota

    def worst(n: int) -> float:
        left = collection_probability(n, quota, study.low)
        if study.low == study.high:
            return left
        return min(left, collection_probability(n, quota, study.high))

    at_budget = worst(study.budget)
    if (quota.unsafe > 0 and study.low == 0) or (quota.safe > 0 and study.high == 1):
        return CollectionPlan(None, at_budget, None, None, "impossible")

    target = study.target_pct / 100
    # 예산과 독립적으로 탐색하며 MAX_CASES + 1은 범위 초과를 나타낸다.
    low, high = quota.safe + quota.unsafe, MAX_CASES + 1
    while low < high:
        mid = (low + high) // 2
        if worst(mid) >= target - TARGET_TOL:
            high = mid
        else:
            low = mid + 1

    if low > MAX_CASES:
        return CollectionPlan(None, at_budget, None, None, "out_of_range")
    previous = worst(low - 1) if low else None
    status = "within_budget" if low <= study.budget else "over_budget"
    return CollectionPlan(low, at_budget, worst(low), previous, status)
