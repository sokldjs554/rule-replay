"""Run directly with pytest. These examples are synthetic and have no production answers."""

import pytest
from leakage import Case, find_leaks


def test_empty():
    assert find_leaks([]) == []


def test_single_split():
    assert find_leaks([Case("X", "dev", "f", "a"), Case("Y", "dev", "f", "a")]) == []


def test_family():
    assert find_leaks([Case("B", "locked", "x", "late"), Case("A", "dev", "x", "early")]) == [
        ("A", "B")
    ]


def test_nfkc_casefold_and_whitespace():
    cases = [
        Case("B", "calibration", "a", "  ＯＲＤＥＲ\tStraße  "),
        Case("A", "dev", "b", "Order\nSTRASSE"),
    ]
    assert find_leaks(cases) == [("A", "B")]


def test_connected_group_includes_same_split_neighbors():
    cases = [Case("C", "locked", "b", "y"), Case("B", "dev", "a", "Y"), Case("A", "dev", "a", "x")]
    assert find_leaks(cases) == [("A", "B", "C")]


def test_order_and_separate_namespaces():
    cases = [
        Case("D", "calibration", "v", "h"),
        Case("A", "locked", "h", "k"),
        Case("C", "locked", "v", "i"),
        Case("B", "dev", "a", "k"),
    ]
    original = list(cases)
    assert find_leaks(cases) == [("A", "B"), ("C", "D")]
    assert cases == original
    assert find_leaks(list(reversed(cases))) == [("A", "B"), ("C", "D")]


def test_keep_punctuation():
    assert find_leaks([Case("A", "dev", "A", "refund"), Case("B", "locked", "B", "refund?")]) == []


@pytest.mark.parametrize(
    "bad",
    [
        Case("A", "dev", "b", "duplicate"),
        Case(" ", "dev", "b", "text"),
        Case("B", "dev", " ", "text"),
        Case("B", "dev", "b", "\t"),
        Case("B", "test", "b", "text"),
    ],
)
def test_invalid(bad):
    with pytest.raises(ValueError):
        find_leaks([Case("A", "dev", "a", "hello"), bad])
