"""Optional offline cross-check. SciPy is not needed by the server or demo."""

from math import isfinite, nextafter
from random import Random

from scipy import __version__
from scipy.stats import beta

from rule_replay.experiments.closure_bounds import assess, upper_limit
from rule_replay.experiments.closure_inputs import TAIL_ALPHA, calibration


def main():
    rng = Random(40)
    tails = (0.001, TAIL_ALPHA, 0.05, 0.5, 0.9, nextafter(1.0, 0.0))
    grid = [(k, n, a) for n in (1, 10, 100, 10000) for k in {0, n // 2, n - 1} for a in tails]
    for _ in range(300):
        n = rng.randint(1, 200)
        grid.append((rng.randrange(n), n, rng.random()))
    grid.append((0, 10000, nextafter(0.0, 1.0)))
    errors = []
    for k, n, alpha in grid:
        actual = upper_limit(k, n, alpha)
        reference = beta.isf(alpha, k + 1, n - k)
        if actual is None or not isfinite(actual) or not isfinite(reference):
            raise ValueError("비교할 유한한 상한이 필요합니다.")
        errors.append(abs(actual - reference))
    print(f"SciPy {__version__} · {len(grid)} limits · max absolute error {max(errors):.3g}")
    if max(errors) > 1e-8:
        raise ValueError("정확 이항 상한 오차가 허용 범위를 넘었습니다.")

    cases = calibration()
    for counts in cases.values():
        result = assess(counts)
        x, y, z, w = (
            counts.safe_allowed,
            counts.safe_held,
            counts.unsafe_allowed,
            counts.unsafe_held,
        )
        for k, n, limit, lower in (
            (z, x + z, result.error_upper, False),
            (z, z + w, result.escape_upper, False),
            (x, x + y, result.coverage_lower, True),
        ):
            if n == 0:
                if limit is not None:
                    raise ValueError("빈 분모의 한계는 미정입니다.")
                continue
            if lower:
                expected = 0.0 if k == 0 else beta.ppf(TAIL_ALPHA, k, n - k + 1)
            else:
                expected = 1.0 if k == n else beta.isf(TAIL_ALPHA, k + 1, n - k)
            if limit is None or not abs(limit - expected) <= 1e-8:
                raise ValueError("보정 집계의 한계가 다릅니다.")
    print(f"{len(cases)} calibration groups verified")


if __name__ == "__main__":
    main()
