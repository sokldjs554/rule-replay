import pytest
from sampling_demo import hypothetical
from sampling_stats import Assessment, Counts, Trial, assess, summarize


def test_order_and_repeated_family():
    rows = (
        Trial("first", "X", "independent", "clear"),
        Trial("second", "X", "independent", "unknown"),
        Trial("third", "X", "independent", "violation"),
    )
    expected = Counts(families=1, independent=1, violations=1, unknown=0)
    for samples in (rows, rows[::-1]):
        assert summarize(samples) == expected
        assert assess(samples) == Assessment(expected, "block", None)


def test_mixed_source_at_threshold():
    rows = hypothetical(299)
    calibration = Trial("cal-1", rows[0].family, "calibration", "clear")
    before = assess(rows)
    after = assess(rows + (calibration,))

    assert before.counts == Counts(299, 299, 0, 0)
    assert before.upper == pytest.approx(0.00996914679290, abs=1e-12)
    assert before.status == "sufficient"
    assert after.counts == Counts(299, 298, 0, 0)
    assert after.upper == pytest.approx(0.01000243243768, abs=1e-12)
    assert after.status == "hold"
