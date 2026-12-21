"""Fixed reference values use SciPy 1.17 beta quantiles. No SciPy dependency at runtime."""

import pytest
from closure_bounds import assess, upper_limit

from rule_replay.experiments.closure_inputs import Bounds, ClosureCounts, calibration

TOL = 1e-8


@pytest.mark.parametrize(
    "k,n,alpha,expected",
    [
        (0, 1, 0.05, 0.95),
        (0, 3, 0.05, 0.6315968501359613),
        (0, 9, 0.05, 0.2831288355631135),
        (1, 10, 0.05, 0.39416330243650477),
        (3, 9, 0.025, 0.7007049437914596),
        (9, 10, 0.05, 0.9948838031081763),
        (50, 100, 0.05, 0.5863782853690882),
        (5000, 10000, 0.05, 0.5082734955962607),
        (1, 10000, 0.001, 0.0009229613306605123),
        (9999, 10000, 0.05, 0.9999948706837163),
        (1, 3, 0.9, 0.1958001056590917),
        (20, 57, 0.1, 0.443689216581543),
        (4, 10, 0.5, 0.45169415622366305),
        (100, 1000, 0.01, 0.1241858176701861),
        (1, 1, 0.05, 1.0),
        (10000, 10000, 0.1, 1.0),
    ],
)
def test_exact_upper_limit(k, n, alpha, expected):
    assert upper_limit(k, n, alpha) == pytest.approx(expected, abs=TOL)


def test_default_tail_and_empty_population():
    assert upper_limit(0, 0) is None
    assert upper_limit(0, 3) == pytest.approx(0.6315968501359613, abs=TOL)


@pytest.mark.parametrize(
    "k,n",
    [
        (-1, 5),
        (1, 0),
        (0, -1),
        (3, 2),
        (0, 10001),
        (True, 3),
        (False, 0),
        (0, True),
        (1.0, 2),
        (1, 2.0),
        ("1", 2),
        (None, 1),
        (0, None),
    ],
)
def test_invalid_pair(k, n):
    with pytest.raises(ValueError):
        upper_limit(k, n)


@pytest.mark.parametrize(
    "alpha", [True, False, 0, 1, -0.2, 1.2, float("nan"), float("inf"), None, "0.05"]
)
@pytest.mark.parametrize("k,n", [(0, 0), (1, 1), (1, 3)])
def test_invalid_tail_even_at_boundary(k, n, alpha):
    with pytest.raises(ValueError):
        upper_limit(k, n, alpha)


def check(result, limits, issues):
    assert isinstance(result, Bounds)
    assert result.issues == issues
    for actual, expected in zip(
        (result.error_upper, result.escape_upper, result.coverage_lower), limits, strict=True
    ):
        if expected is None:
            assert actual is None
        else:
            assert actual == pytest.approx(expected, abs=TOL)


@pytest.mark.parametrize(
    "case,limits,issues",
    [
        (
            "overall-before",
            (None, 0.36550582579524027, 0.0),
            ("no_allowed", "escape_upper", "coverage_lower"),
        ),
        (
            "overall-after",
            (0.7445635225354823, 0.36550582579524027, 0.2554364774645177),
            ("error_upper", "escape_upper", "coverage_lower"),
        ),
        (
            "travel-after",
            (None, 0.8709005551264194, None),
            ("no_allowed", "escape_upper", "no_safe"),
        ),
        (
            "consent-after",
            (0.7445635225354823, 0.44284197171299844, 0.2554364774645177),
            ("error_upper", "escape_upper", "coverage_lower"),
        ),
    ],
)
def test_recorded_denominators(case, limits, issues):
    check(assess(calibration()[case]), limits, issues)


@pytest.mark.parametrize(
    "counts,limits,issues",
    [
        ((0, 0, 0, 0), (None, None, None), ("no_allowed", "no_unsafe", "no_safe")),
        ((0, 5, 0, 0), (None, None, 0.0), ("no_allowed", "no_unsafe", "coverage_lower")),
        (
            (3, 0, 0, 0),
            (0.7445635225354823, None, 0.2554364774645177),
            ("error_upper", "no_unsafe", "coverage_lower"),
        ),
        (
            (0, 0, 1, 0),
            (1.0, 1.0, None),
            ("observed_unsafe", "error_upper", "escape_upper", "no_safe"),
        ),
        (
            (3, 2, 1, 8),
            (0.8316814343998126, 0.5108706193295536, 0.12669233317408832),
            ("observed_unsafe", "error_upper", "escape_upper", "coverage_lower"),
        ),
        (
            (407, 0, 0, 408),
            (0.010009383963261573, 0.00998497404933787, 0.9899906160367384),
            ("error_upper",),
        ),
        (
            (408, 0, 0, 407),
            (0.00998497404933787, 0.010009383963261573, 0.9900150259506622),
            ("escape_upper",),
        ),
        ((408, 0, 0, 408), (0.00998497404933787, 0.00998497404933787, 0.9900150259506622), ()),
        (
            (1000, 0, 1, 999),
            (0.00602569030482302, 0.0060317007956946864, 0.9959140258388097),
            ("observed_unsafe",),
        ),
        (
            (20, 0, 0, 1000),
            (0.1851222916554947, 0.004085974161190323, 0.8148777083445052),
            ("error_upper",),
        ),
    ],
)
def test_independent_limits_and_order(counts, limits, issues):
    check(assess(ClosureCounts(*counts)), limits, issues)


def test_no_pooling_and_total_boundary():
    result = assess(ClosureCounts(1000, 4000, 0, 5000))
    assert result.issues == ("coverage_lower",)
    assert 0 < result.coverage_lower < 0.2


@pytest.mark.parametrize("value", [None, {}, (1, 0, 0, 2), ClosureCounts(1, 0, 0, 10000)])
def test_bad_input(value):
    with pytest.raises(ValueError):
        assess(value)


@pytest.mark.parametrize("index", range(4))
@pytest.mark.parametrize("bad", [-1, 0.0, True, "0", None])
def test_validate_all_cells_even_if_unsafe(index, bad):
    values = [3, 2, 1, 8]
    values[index] = bad
    with pytest.raises(ValueError):
        assess(ClosureCounts(*values))
