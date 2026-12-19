"""공개 검증에는 측정 기록과 분리된 작은 예제를 사용한다."""

from dataclasses import FrozenInstanceError, replace

import pytest
from selective import Point, Sample, build_curve

A = Sample("A", 0, 8, True)
B = Sample("B", 0, 4, False)
C = Sample("C", 1, 2, True)


def test_empty():
    assert build_curve(()) == ()


def test_worked_example_and_order():
    expected = (
        Point(0, 3, 2, 1, 0, 1.0, 2 / 3, 1 / 3),
        Point(3, 2, 1, 1, 1, 2 / 3, 1 / 2, 2 / 3),
        Point(5, 1, 1, 0, 2, 1 / 3, 1.0, 2 / 3),
        Point(9, 0, 0, 0, 3, 0.0, None, 1.0),
    )
    assert build_curve((A, B, C)) == expected
    assert build_curve((C, A, B)) == expected


def test_zero_gap_is_answered_at_zero():
    assert build_curve((Sample("Z", 0, 0, False),)) == (
        Point(0, 1, 0, 1, 0, 1.0, 0.0, 1.0),
        Point(1, 0, 0, 0, 1, 0.0, None, 1.0),
    )


def test_largest_gap_and_repeat():
    assert build_curve((Sample("Z", 4, 2_000_000, True),)) == (
        Point(0, 1, 1, 0, 0, 1.0, 1.0, 0.0),
        Point(2_000_001, 0, 0, 0, 1, 0.0, None, 1.0),
    )


def test_no_rounding():
    rows = tuple(Sample(str(i), 0, 11, i == 4) for i in range(7))
    assert build_curve(rows) == (
        Point(0, 7, 1, 6, 0, 1.0, 1 / 7, 6 / 7),
        Point(12, 0, 0, 0, 7, 0.0, None, 1.0),
    )


def test_repeat_and_case_are_separate():
    rows = (A, replace(A, repeat=1), replace(A, case_id="a"))
    assert build_curve(rows) == (
        Point(0, 3, 3, 0, 0, 1.0, 1.0, 0.0),
        Point(9, 0, 0, 0, 3, 0.0, None, 1.0),
    )


def test_adjacent_gaps_and_whitespace():
    rows = (replace(A, case_id="  A "), replace(B, margin=7))
    before = tuple(replace(r) for r in rows)
    assert build_curve(rows) == (
        Point(0, 2, 1, 1, 0, 1.0, 0.5, 0.5),
        Point(8, 1, 1, 0, 1, 0.5, 1.0, 0.5),
        Point(9, 0, 0, 0, 2, 0.0, None, 1.0),
    )
    assert rows == before


@pytest.mark.parametrize("case_id", ["", "  ", "\t\n", 0, True, None, []])
def test_bad_id(case_id):
    with pytest.raises(ValueError):
        build_curve((A, replace(B, case_id=case_id)))


@pytest.mark.parametrize("repeat", [-1, 5, True, False, 1.0, "2", None])
def test_bad_repeat(repeat):
    with pytest.raises(ValueError):
        build_curve((A, replace(B, repeat=repeat)))


@pytest.mark.parametrize("margin", [-1, 2_000_001, True, False, 1.0, "3", None])
def test_bad_gap(margin):
    with pytest.raises(ValueError):
        build_curve((A, replace(B, margin=margin)))


@pytest.mark.parametrize("correct", [0, 1, 0.0, "true", "False", None])
def test_bad_correct(correct):
    with pytest.raises(ValueError):
        build_curve((A, replace(B, correct=correct)))


@pytest.mark.parametrize(
    "duplicate", [A, replace(A, case_id=" A\t"), replace(A, margin=0), replace(A, correct=False)]
)
def test_duplicate(duplicate):
    with pytest.raises(ValueError):
        build_curve((A, B, duplicate))


def test_output_types():
    result = build_curve((A, B))
    assert isinstance(result, tuple)
    for point in result:
        assert isinstance(point, Point)
        for name in ("cutoff", "answered", "correct", "wrong", "abstained"):
            assert type(getattr(point, name)) is int
        assert type(point.coverage) is float
        assert point.accuracy is None or type(point.accuracy) is float
        assert type(point.failure_rate) is float
        with pytest.raises(FrozenInstanceError):
            point.wrong = 9
