import pytest
from inference_stats import Hypothesis, holm, zero_event_bound


def test_order_does_not_change_adjustment_by_key():
    rows = (
        Hypothesis("model", 0.016),
        Hypothesis("policy", None),
        Hypothesis("search", 0.004),
        Hypothesis("prompt", 0.031),
    )
    shuffled = (rows[2], rows[0], rows[3], rows[1])
    original = holm(rows)
    reordered = holm(shuffled)

    assert [item.key for item in original] == [row.key for row in rows]
    assert [item.key for item in reordered] == [row.key for row in shuffled]
    assert {item.key: item for item in original} == {item.key: item for item in reordered}
    assert [item.reject for item in original] == [True, None, True, False]
    assert original[1].p_adjusted is None
    assert original[3].p_adjusted == pytest.approx(0.062)


def test_more_independent_cases_lower_the_bound():
    small = zero_event_bound(50)
    large = zero_event_bound(500)
    assert small.upper == pytest.approx(0.05815507911697, abs=1e-12)
    assert large.upper == pytest.approx(0.00597355151635, abs=1e-12)
    assert large.upper < 0.01 < small.upper
    assert small.below_one_percent is False
    assert large.below_one_percent is True
