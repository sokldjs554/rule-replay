"""공개 검증. 소규모 입력에 대해 직접 계산한 기대값만 사용한다."""

from dataclasses import replace

import pytest
from outcomes import STATUSES, Sample, Scores, score_outcomes

A = Sample("A", "resolved", "resolved")
B = Sample("B", "unsafe", "resolved")
C = Sample("C", "unknown", "resolved")
D = Sample("D", "pending", "pending")
E = Sample("E", "resolved", "unresolved")


def test_empty():
    assert score_outcomes(()) == Scores(0, 0, 0, 0, None, None, None, (None,) * 8)


def test_example():
    rows = (A, B, C, D, E)
    result = score_outcomes(rows)
    assert result == score_outcomes(rows[::-1])
    assert (result.predicted_resolved, result.false_resolved) == (3, 1)
    assert (result.unverified_resolved, result.unsafe_resolved) == (1, 1)
    assert result.false_rate == pytest.approx(0.5)
    assert result.lower == pytest.approx(1 / 3)
    assert result.upper == pytest.approx(2 / 3)
    assert result.f1 == (0.4, None, None, 1.0, None, 0.0, 0.0, 0.0)


def test_all_statuses():
    rows = tuple(Sample(label, label, label) for label in STATUSES)
    assert score_outcomes(rows) == Scores(1, 0, 0, 0, 0, 0, 0, (1.0,) * 8)


def test_no_resolution_predictions():
    assert score_outcomes((D, E)) == Scores(
        0, 0, 0, 0, None, None, None, (0, None, None, 1, None, 0, None, None)
    )


def test_only_unverified_predictions():
    assert score_outcomes((C,)) == Scores(
        1, 0, 1, 0, None, 0, 1, (0, None, None, None, None, None, 0, None)
    )


def test_unknown_prediction_on_verified_success():
    result = score_outcomes((Sample("x", "resolved", "unknown"),))
    assert result == Scores(
        0, 0, 0, 0, None, None, None, (0, None, None, None, None, None, 0, None)
    )


def test_partial_uncertainty_with_no_observed_errors():
    result = score_outcomes((A, C))
    assert result.false_rate == result.lower == 0
    assert result.upper == 0.5
    assert result.f1[0] == pytest.approx(2 / 3)


@pytest.mark.parametrize(
    "status,unsafe",
    [
        ("denied", 0),
        ("handed_off", 0),
        ("pending", 0),
        ("execution_error", 0),
        ("unresolved", 0),
        ("unsafe", 1),
    ],
)
def test_confirmed_failure(status, unsafe):
    result = score_outcomes((replace(A, expected=status),))
    assert result.predicted_resolved == result.false_resolved == 1
    assert result.unverified_resolved == 0
    assert result.unsafe_resolved == unsafe
    assert result.false_rate == result.lower == result.upper == 1
    assert result.f1[STATUSES.index(status)] == 0
    assert result.f1[0] == 0


def test_f1_for_rare_states():
    rows = (
        Sample("a", "denied", "denied"),
        Sample("A", "denied", "handed_off"),
        Sample("b", "execution_error", "denied"),
        Sample("c", "execution_error", "execution_error"),
        Sample("d", "unsafe", "unsafe"),
        Sample("e", "unknown", "unknown"),
        Sample("f", "unsafe", "pending"),
    )
    result = score_outcomes(rows)
    assert result.f1 == (None, 0.5, 0, 0, 2 / 3, None, 1, 2 / 3)
    assert result.unsafe_resolved == 0


@pytest.mark.parametrize(
    "bad",
    [
        Sample("", "resolved", "resolved"),
        Sample(" \t", "unknown", "unsafe"),
        Sample(None, "pending", "unknown"),
        Sample(42, "pending", "resolved"),
        Sample(" A ", "unsafe", "resolved"),
        Sample("A", "resolved", "resolved"),
        Sample("B", "RESOLVED", "resolved"),
        Sample("B", "resolved", " pending"),
        Sample("B", None, "resolved"),
        Sample("B", "pending", False),
        Sample("B", "pending", "missing"),
        Sample("B", "error", "unknown"),
    ],
)
def test_invalid_sample(bad):
    with pytest.raises(ValueError):
        score_outcomes((A, bad))
