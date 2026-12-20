"""실습 32 공개 계약. 기대 길이와 대상 쌍은 직접 지정했다."""

from itertools import permutations

import pytest
from trace_overlap import Pair, lcs_length, review_pairs

from rule_replay.holdout.traces import Trace, demo


@pytest.mark.parametrize(
    ("a", "b", "expected"),
    [
        ((), (), 0),
        (("a",), (), 0),
        (("read",), ("read",), 1),
        (("read",), ("READ",), 0),
        (("read",), ("reader",), 0),
        (("a b",), ("a", "b"), 0),
        (("a", "b", "c"), ("c", "b", "a"), 1),
        (("a", "b", "a", "c"), ("a", "a", "c"), 3),
        (("a", "b", "c", "d"), ("a", "c", "x", "d"), 3),
        (("x", "x", "x"), ("x", "x"), 2),
        (("x", "x", "y"), ("x", "y", "x"), 2),
        (("a", "b", "c", "b", "d", "a", "b"), ("b", "d", "c", "a", "b", "a"), 4),
        (("v1", "v2"), ("v10", "v20"), 0),
        (("접수", "철회", "재시도"), ("철회", "접수", "재시도"), 2),
        (("a",) * 1200, ("a", "a", "b"), 2),
    ],
)
def test_sequences(a, b, expected):
    assert lcs_length(a, b) == expected
    assert lcs_length(b, a) == expected


def row(key, split, tokens, domain="travel", family=None):
    return Trace(id=key, domain=domain, split=split, tokens=tuple(tokens), family=family or key)


A = row("A", "dev", "abc")
B = row("B", "calibration", "ab")
C = row("C", "locked", "ac")


@pytest.mark.parametrize(
    ("limit", "expected"),
    [
        (1, (Pair("A", "B", 2, 5), Pair("A", "C", 2, 5), Pair("B", "C", 1, 4))),
        (50, (Pair("A", "B", 2, 5), Pair("A", "C", 2, 5), Pair("B", "C", 1, 4))),
        (51, (Pair("A", "B", 2, 5), Pair("A", "C", 2, 5))),
        (80, (Pair("A", "B", 2, 5), Pair("A", "C", 2, 5))),
        (81, ()),
        (100, ()),
    ],
)
def test_threshold_and_order(limit, expected):
    for rows in permutations((C, B, A)):
        assert review_pairs(rows, limit) == expected


@pytest.mark.parametrize("limit", [0, 101, -1, True, False, 90.0, "90", None])
def test_invalid_threshold_even_without_rows(limit):
    with pytest.raises(ValueError):
        review_pairs((), limit)


@pytest.mark.parametrize(
    "rows",
    [
        (A, A),
        (A, row("A", "locked", "x", "consent")),
        (row("K", "dev", ""),),
        (A, row("E", "dev", ("ok", "  "))),
        (row("Z", "locked", ("",)),),
    ],
)
def test_invalid_records(rows):
    with pytest.raises(ValueError):
        review_pairs(rows)


@pytest.mark.parametrize(
    ("rows", "expected"),
    [
        ((), ()),
        ((A,), ()),
        ((A, row("X", "dev", "abc")), ()),
        ((A, row("X", "locked", "abc", "consent")), ()),
        ((A, row("X", "locked", "abc", family="A")), (Pair("A", "X", 3, 6),)),
        ((A, row("X", "locked", "xyz", family="A")), ()),
        ((B, row("a", "locked", "ab")), (Pair("B", "a", 2, 4),)),
        ((A, row("X", "locked", ("a", "b", "c "))), ()),
    ],
)
def test_scope(rows, expected):
    assert review_pairs(rows, 100) == expected


def test_no_rounding_up():
    a = row("L", "dev", "aa")
    b = row("R", "locked", "a")
    assert review_pairs((a, b), 66) == (Pair("L", "R", 1, 3),)
    assert review_pairs((a, b), 67) == ()


def test_public_demo_default():
    assert review_pairs(demo().traces) == (
        Pair("C-01", "C-02", 9, 18),
        Pair("C-01", "C-03", 8, 17),
        Pair("C-02", "C-03", 8, 17),
        Pair("T-01", "T-02", 7, 14),
        Pair("T-01", "T-03", 6, 13),
        Pair("T-02", "T-03", 6, 13),
    )


def test_public_demo_high_threshold():
    assert review_pairs(demo().traces, 95) == (
        Pair("C-01", "C-02", 9, 18),
        Pair("T-01", "T-02", 7, 14),
    )
