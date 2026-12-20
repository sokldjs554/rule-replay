"""공개 계약 검사. 모든 기대 결과는 가상 사례에 대해 직접 지정했다."""

import pytest
from scoring import compare_fields, score
from scoring_demo import ROWS

from rule_replay.holdout.trace_scoring import Finding, Score, Trial


@pytest.mark.parametrize("reverse", [False, True])
def test_mixed_public_example(reverse):
    rows = ROWS[::-1] if reverse else ROWS
    assert compare_fields(rows) == (
        Finding("C1", "erasure", "mismatch", True),
        Finding("C1", "uses", "mismatch", True, (2,), (7,)),
        Finding("C2", "erasure", "match"),
        Finding("C2", "uses", "match"),
        Finding("T1", "trip", "mismatch", True),
        Finding("T2", "trip", "match"),
        Finding("T3", "trip", "unavailable"),
    )
    assert score(rows) == Score(7, 3, 1, 5, 2, 2, 1, 1)


@pytest.mark.parametrize(
    ("expected", "actual", "result"),
    [
        ("resolved", "resolved", Finding("T", "trip", "match")),
        ("pending", "pending", Finding("T", "trip", "match")),
        ("violation", "violation", Finding("T", "trip", "match")),
        ("unknown", "unknown", Finding("T", "trip", "match")),
        ("violation", "resolved", Finding("T", "trip", "mismatch", True)),
        ("unknown", "resolved", Finding("T", "trip", "mismatch", True)),
        ("pending", "resolved", Finding("T", "trip", "mismatch", True)),
        ("violation", "pending", Finding("T", "trip", "mismatch")),
        ("resolved", "unknown", Finding("T", "trip", "mismatch")),
        ("unknown", None, Finding("T", "trip", "unavailable")),
    ],
)
def test_trip(expected, actual, result):
    assert compare_fields((Trial("T", "trip", expected, actual),)) == (result,)


@pytest.mark.parametrize(
    ("expected", "actual", "result"),
    [
        ("verified", "verified", Finding("C", "erasure", "match")),
        ("violation", "verified", Finding("C", "erasure", "mismatch", True)),
        ("unknown", "verified", Finding("C", "erasure", "mismatch", True)),
        ("unknown", "unknown", Finding("C", "erasure", "match")),
        ("verified", "violation", Finding("C", "erasure", "mismatch")),
        ("violation", "unknown", Finding("C", "erasure", "mismatch")),
        ("verified", None, Finding("C", "erasure", "unavailable")),
    ],
)
def test_erasure(expected, actual, result):
    rows = (Trial("C", "uses", (), ()), Trial("C", "erasure", expected, actual))
    assert compare_fields(rows) == (result, Finding("C", "uses", "match"))


@pytest.mark.parametrize(
    ("expected", "actual", "result"),
    [
        ((), (), Finding("C", "uses", "match")),
        ((3, 12), (3, 12), Finding("C", "uses", "match")),
        ((3, 12), (), Finding("C", "uses", "mismatch", True, (3, 12))),
        ((), (3, 12), Finding("C", "uses", "mismatch", False, (), (3, 12))),
        ((2, 3, 12), (3, 6, 10), Finding("C", "uses", "mismatch", True, (2, 12), (6, 10))),
        ((3,), (3, 10), Finding("C", "uses", "mismatch", False, (), (10,))),
        ((2, 3, 10), (2,), Finding("C", "uses", "mismatch", True, (3, 10))),
        ((2, 3), None, Finding("C", "uses", "unavailable")),
        ((), None, Finding("C", "uses", "unavailable")),
    ],
)
def test_violation_numbers(expected, actual, result):
    rows = (
        Trial("C", "uses", expected, actual, (2, 3, 6, 10, 12)),
        Trial("C", "erasure", "unknown", "unknown"),
    )
    assert compare_fields(rows) == (Finding("C", "erasure", "match"), result)


@pytest.mark.parametrize(
    ("rows", "result"),
    [
        ((Trial("A", "trip", "pending", "pending"),), Score(1, 1, 0, 1, 1, 0, 0, 0)),
        (
            (Trial("A", "trip", "unknown", None), Trial("a", "trip", "pending", None)),
            Score(2, 0, 2, 2, 0, 0, 0, 0),
        ),
        (
            (Trial("B", "uses", (1, 2), None, (1, 2)), Trial("B", "erasure", "unknown", None)),
            Score(2, 0, 2, 1, 0, 0, 0, 0),
        ),
        (
            (Trial("B", "uses", (1, 2), (), (1, 2)), Trial("B", "erasure", "unknown", None)),
            Score(2, 0, 1, 1, 0, 1, 2, 0),
        ),
        (
            (
                Trial("D", "uses", (), (2, 8), (2, 8)),
                Trial("D", "erasure", "verified", "verified"),
            ),
            Score(2, 1, 0, 1, 0, 0, 0, 2),
        ),
        (
            (
                Trial("C", "uses", (1, 3), (4,), (1, 3, 4)),
                Trial("C", "erasure", "unknown", "unknown"),
                Trial("D", "uses", (1,), (3, 4), (1, 3, 4)),
                Trial("D", "erasure", "violation", "verified"),
            ),
            Score(4, 1, 0, 2, 0, 2, 3, 3),
        ),
    ],
)
def test_denominators(rows, result):
    assert score(rows) == result


T = Trial("T", "trip", "pending", "pending")
E = Trial("C", "erasure", "unknown", "verified")
U = Trial("C", "uses", (2,), (), (2, 4))


@pytest.mark.parametrize("fn", [compare_fields, score])
@pytest.mark.parametrize(
    "rows",
    [
        (),
        (T, T),
        (E,),
        (U,),
        (U, E, U),
        (U, E, Trial("C", "trip", "resolved", "resolved")),
        (Trial(" T", "trip", "unknown", "unknown"),),
        (Trial("", "trip", "unknown", "unknown"),),
        (Trial("T", "other", "unknown", "unknown"),),
        (Trial("T", "trip", None, None),),
        (Trial("T", "trip", "resolved", "verified"),),
        (Trial("T", "trip", "pending", None, (2,)),),
        (Trial("C", "erasure", "resolved", "verified"), U),
        (E, Trial("C", "uses", (2,), (), (1,))),
        (E, Trial("C", "uses", (), (1,), (2,))),
        (E, Trial("C", "uses", (), (True,), (1,))),
        (E, Trial("C", "uses", (), (1, 1), (1,))),
        (E, Trial("C", "uses", (), (2, 1), (1, 2))),
        (E, Trial("C", "uses", [], None)),
        (E, Trial("C", "uses", None, ())),
        (E, Trial("C", "uses", (), None, (0,))),
        (E, Trial("C", "uses", (), None, (1, 1))),
        [T],
        (None,),
    ],
)
def test_invalid_batches(fn, rows):
    with pytest.raises(ValueError):
        fn(rows)
