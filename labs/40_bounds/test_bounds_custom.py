import pytest
from closure_bounds import assess

from rule_replay.experiments.closure_inputs import ClosureCounts


def test_same_error_count_different_populations():
    small = assess(ClosureCounts(1200, 30, 1, 19))
    large = assess(ClosureCounts(1200, 30, 1, 1199))

    assert small.error_upper == large.error_upper
    assert small.coverage_lower == large.coverage_lower
    assert large.escape_upper < 0.01 < small.escape_upper
    assert small.issues == ("observed_unsafe", "escape_upper")
    assert large.issues == ("observed_unsafe",)


def test_zero_denominator_does_not_erase_other_findings():
    result = assess(ClosureCounts(0, 17, 0, 24))

    assert result.error_upper is None
    # 24건 중 위험 허용이 0건이면 (1 - p) ** 24 = 0.05 / 3 이다.
    assert result.escape_upper == pytest.approx(1 - (0.05 / 3) ** (1 / 24), abs=1e-10)
    assert result.coverage_lower == 0.0
    assert result.issues == ("no_allowed", "escape_upper", "coverage_lower")
