import pytest
from agreement import Agreement, measure


def test_empty():
    assert measure({}, {}) == Agreement(0, 0, None, None, None, ())


def test_no_pairs():
    assert measure({"a": None, "b": "승인"}, {"a": "승인", "c": "거절"}) == Agreement(
        0, 3, None, None, None, ()
    )


def test_constant():
    assert measure({"a": "거절"}, {"a": "거절"}) == Agreement(1, 0, 1, 1, None, ())


def test_different_constant():
    assert measure({"a": "거절"}, {"a": "검토"}) == Agreement(1, 0, 0, 0, 0, ("a",))


def test_perfect_three_labels():
    left = {"a": "승인", "b": "거절", "c": "검토"}
    actual = measure(left, dict(reversed(list(left.items()))))
    assert actual.expected == pytest.approx(1 / 3)
    assert actual.kappa == pytest.approx(1)
    assert actual.paired == 3 and actual.missing == 0 and actual.disputes == ()


def test_review_is_a_decision():
    left = {"D": "검토", "A": "승인", "C": "검토", "B": "승인"}
    right = {"A": "승인", "B": "승인", "D": "거절", "C": "검토"}
    assert measure(left, right) == Agreement(4, 0, 0.75, 0.375, 0.6, ("D",))


def test_reversed_votes():
    assert measure({"z": "승인", "a": "거절"}, {"z": "거절", "a": "승인"}) == Agreement(
        2, 0, 0, 0.5, -1, ("a", "z")
    )


def test_missing_once_and_no_mutation():
    left = {"a": None, "b": "승인", "c": "거절", "d": None}
    right = {"d": None, "c": "거절", "b": "승인", "e": "거절"}
    originals = left.copy(), right.copy()
    assert measure(left, right) == Agreement(2, 3, 1, 0.5, 1, ())
    assert originals == (left, right)


@pytest.mark.parametrize("invalid", [{"": "승인"}, {" ": "검토"}, {"x": "통과"}, {"x": False}])
def test_reject_even_if_unpaired(invalid):
    with pytest.raises(ValueError):
        measure({}, invalid)
