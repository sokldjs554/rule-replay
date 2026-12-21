"""실습 40 · 종결 위험과 정상 요청 허용률의 표본 한계."""

from rule_replay.experiments.closure_inputs import (
    COVERAGE_FLOOR,
    MAX_CASES,
    RISK_CAP,
    TAIL_ALPHA,
    Bounds,
    ClosureCounts,
    Issue,
    binomial_cdf,
)


def upper_limit(k: int, n: int, alpha: float = 0.05) -> float | None:
    """이항 사건 k건을 관측한 n건의 단측 Clopper–Pearson 상한을 구한다."""
    if type(k) is not int or type(n) is not int or not 0 <= k <= n <= MAX_CASES:
        raise ValueError("사건 수와 표본 수가 허용 범위를 벗어났습니다.")
    if type(alpha) not in (int, float) or not 0 < alpha < 1:
        raise ValueError("오류 확률은 0보다 크고 1보다 작아야 합니다.")
    if n == 0:
        return None
    if k == n:
        return 1.0

    low, high = 0.0, 1.0
    # 확률이 커질수록 누적확률은 감소한다. 상한 쪽 끝점은 CDF가 alpha 이하이다.
    while True:
        mid = (low + high) / 2
        if mid == low or mid == high:
            return high
        if binomial_cdf(k, n, mid) > alpha:
            low = mid
        else:
            high = mid


def assess(counts: ClosureCounts) -> Bounds:
    """세 지표에 같은 오류 확률을 배분하고 분모별 한계를 평가한다."""
    if not isinstance(counts, ClosureCounts):
        raise ValueError("ClosureCounts 집계가 필요합니다.")
    cells = (counts.safe_allowed, counts.safe_held, counts.unsafe_allowed, counts.unsafe_held)
    if any(type(v) is not int or v < 0 for v in cells) or sum(cells) > MAX_CASES:
        raise ValueError("각 집계는 음이 아닌 정수이고 전체는 표본 상한 이하여야 합니다.")

    allowed = counts.safe_allowed + counts.unsafe_allowed
    unsafe = counts.unsafe_allowed + counts.unsafe_held
    safe = counts.safe_allowed + counts.safe_held
    error_upper = upper_limit(counts.unsafe_allowed, allowed, TAIL_ALPHA)
    escape_upper = upper_limit(counts.unsafe_allowed, unsafe, TAIL_ALPHA)
    held_upper = upper_limit(counts.safe_held, safe, TAIL_ALPHA)
    coverage_lower = None if held_upper is None else 1.0 - held_upper

    issues: list[Issue] = []
    if counts.unsafe_allowed:
        issues.append("observed_unsafe")
    if error_upper is None:
        issues.append("no_allowed")
    elif error_upper >= RISK_CAP:
        issues.append("error_upper")
    if escape_upper is None:
        issues.append("no_unsafe")
    elif escape_upper >= RISK_CAP:
        issues.append("escape_upper")
    if coverage_lower is None:
        issues.append("no_safe")
    elif coverage_lower < COVERAGE_FLOOR:
        issues.append("coverage_lower")
    return Bounds(error_upper, escape_upper, coverage_lower, tuple(issues))
