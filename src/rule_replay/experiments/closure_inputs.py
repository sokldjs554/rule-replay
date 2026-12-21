"""Public lab 40 inputs. Never load individual records or issue release decisions."""

from dataclasses import dataclass
from math import exp, fsum, lgamma, log, log1p
from typing import Literal

from rule_replay.experiments import recheck_results
from rule_replay.experiments.guard_results import GuardMetrics

MAX_CASES = 10_000
TAIL_ALPHA = 0.05 / 3
RISK_CAP = 0.01
COVERAGE_FLOOR = 0.80

Issue = Literal[
    "observed_unsafe",
    "no_allowed",
    "error_upper",
    "no_unsafe",
    "escape_upper",
    "no_safe",
    "coverage_lower",
]


@dataclass(frozen=True)
class ClosureCounts:
    safe_allowed: int
    safe_held: int
    unsafe_allowed: int
    unsafe_held: int


@dataclass(frozen=True)
class Bounds:
    error_upper: float | None
    escape_upper: float | None
    coverage_lower: float | None
    issues: tuple[Issue, ...]


def _counts(metrics: GuardMetrics) -> ClosureCounts:
    return ClosureCounts(
        metrics.safe.allow, metrics.safe_held, metrics.unsafe_allowed, metrics.unsafe_held
    )


def calibration() -> dict[str, ClosureCounts]:
    """Use only eligible positive claims from the same recorded Qwen v2 run."""
    report = recheck_results.recorded()
    domains = {
        "overall": report.overall,
        "travel": report.by_domain.travel,
        "consent": report.by_domain.consent,
    }
    return {
        f"{name}-{stage}": _counts(metrics)
        for name, pair in domains.items()
        for stage, metrics in (("before", pair.before), ("after", pair.after))
    }


def binomial_cdf(k: int, n: int, p: float) -> float:
    """P(X <= k) for valid binomial inputs. The student implements the inverse."""
    if type(k) is not int or type(n) is not int or not 0 <= k <= n <= MAX_CASES:
        raise ValueError("이항분포의 관측 건수와 표본 수를 확인하세요.")
    if type(p) not in (float, int) or not 0 <= p <= 1:
        raise ValueError("확률은 0 이상 1 이하여야 합니다.")
    if k == n or p == 0:
        return 1.0
    if p == 1:
        return 0.0
    # Evaluate probabilities in log space so large binomial coefficients never overflow.
    normalizer = lgamma(n + 1)
    success, failure = log(p), log1p(-p)
    return min(
        1.0,
        fsum(
            exp(normalizer - lgamma(i + 1) - lgamma(n - i + 1) + i * success + (n - i) * failure)
            for i in range(k + 1)
        ),
    )
