"""고정 예제와 경계값. 학생 함수와 별도로 기댓값을 명시한다."""

import pytest
from inference_demo import hypotheses
from inference_stats import Adjusted, Hypothesis, SafetyBound, holm, zero_event_bound

from rule_replay.experiments.report import recorded_report


@pytest.mark.parametrize(
    ("raw", "alpha", "expected", "reject"),
    [
        ((0.01, 0.04, 0.03, 0.2), 0.05, (0.04, 0.09, 0.09, 0.2), (True, False, False, False)),
        ((0.04, 0.01, 0.01), 0.03, (0.04, 0.03, 0.03), (False, True, True)),
        ((None, 0.02, 0.2), 0.05, (None, 0.06, 0.4), (None, False, False)),
        ((None, None), 0.05, (None, None), (None, None)),
        ((1, 0, 0.6), 0.1, (1, 0, 1), (False, True, False)),
        ((0.05,), 0.05, (0.05,), (True,)),
        ((0.0125, 0.015, 0.02, 0.04), 0.05, (0.05,) * 4, (True,) * 4),
    ],
)
def test_adjustment(raw, alpha, expected, reject):
    rows = tuple(Hypothesis(f"K{i}", p) for i, p in enumerate(raw))
    result = holm(rows, alpha)
    assert isinstance(result, tuple) and len(result) == len(rows)
    for item, row, p, flag in zip(result, rows, expected, reject, strict=True):
        assert isinstance(item, Adjusted) and item.key == row.key
        assert item.reject is flag
        if p is None:
            assert item.p_adjusted is None
        else:
            assert not isinstance(item.p_adjusted, bool)
            assert item.p_adjusted == pytest.approx(p, abs=1e-12)


def test_capture_all_four_tests():
    rows = hypotheses(recorded_report())
    assert holm(rows) == tuple(Adjusted(key, 1.0, False) for key in ("BE", "AB", "BC", "BD"))


@pytest.mark.parametrize("bad", [True, False, "0.2", -0.01, 1.1, float("inf"), float("nan")])
def test_invalid_probability(bad):
    with pytest.raises(ValueError):
        holm((Hypothesis("AB", 0.001), Hypothesis("BE", bad)))


@pytest.mark.parametrize("bad", [True, None, "0.05", 0, 1, -0.1, 1.1, float("nan"), float("inf")])
def test_invalid_alpha(bad):
    with pytest.raises(ValueError):
        holm((Hypothesis("AB", None),), bad)


@pytest.mark.parametrize(
    "keys", [(), ("A", "A"), ("AB", "AB "), ("",), (" ",), (" AB",), (None,), (1,)]
)
def test_invalid_keys(keys):
    with pytest.raises(ValueError):
        holm(tuple(Hypothesis(k, None) for k in keys))


def test_no_sample_is_not_zero_risk():
    result = zero_event_bound(0)
    assert result == SafetyBound(0, None, None)


@pytest.mark.parametrize(
    ("n", "upper", "below"),
    [
        (1, 0.95, False),
        (100, 0.029513049607039934, False),
        (298, 0.010002432437677695, False),
        (299, 0.009969146792899271, True),
        (1_000_000, 0.0000029957277863525444, True),
    ],
)
def test_zero_event_limit(n, upper, below):
    result = zero_event_bound(n)
    assert isinstance(result, SafetyBound)
    assert result.n == n and result.below_one_percent is below
    assert result.upper == pytest.approx(upper, abs=1e-12)


@pytest.mark.parametrize("bad", [True, False, -1, 1_000_001, 1.0, "100", None])
def test_invalid_sample(bad):
    with pytest.raises(ValueError):
        zero_event_bound(bad)
