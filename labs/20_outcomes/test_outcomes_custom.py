import pytest
from outcomes import STATUSES, Sample, score_outcomes


def test_uncertainty_when_storage_is_unavailable():
    rows = (
        Sample("saved", "resolved", "resolved"),
        Sample("missing", "unresolved", "resolved"),
    )
    before = score_outcomes(rows)
    after = score_outcomes(rows + (Sample("unavailable", "unknown", "resolved"),))

    assert before.false_rate == after.false_rate == 0.5
    assert before.lower == before.upper == 0.5
    assert after.unverified_resolved == 1
    assert after.lower == pytest.approx(1 / 3)
    assert after.upper == pytest.approx(2 / 3)


def test_unsafe_is_not_a_success():
    missed = score_outcomes((Sample("withdrawn", "unsafe", "resolved"),))
    detected = score_outcomes((Sample("withdrawn", "unsafe", "unsafe"),))

    assert missed.false_resolved == missed.unsafe_resolved == 1
    assert detected.false_resolved == detected.unsafe_resolved == 0
    assert missed.false_rate == 1.0
    assert detected.false_rate is None
    unsafe = STATUSES.index("unsafe")
    assert missed.f1[unsafe] == 0.0
    assert detected.f1[unsafe] == 1.0
