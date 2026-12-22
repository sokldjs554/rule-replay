"""Public expectations for synthetic cases separate from the recorded outputs."""

from dataclasses import replace

import pytest
from shifts import classify_shift, compare_models

from rule_replay.experiments.policy_pairs import Comparison, PolicyPair, Shift

A, D, R = "승인", "거절", "검토"
KEEP = PolicyPair("C", D, D, D, D)
CHANGE = PolicyPair("A", D, A, D, A)
REVIEW = PolicyPair("B", D, R, D, R)


@pytest.mark.parametrize(
    "case,scope",
    [
        (KEEP, "stable"),
        (CHANGE, "change"),
        (REVIEW, "review"),
        (PolicyPair("X", R, R, R, R), "review"),
        (PolicyPair("Y", R, A, R, A), "change"),
        (PolicyPair("Z", A, D, A, D), "change"),
    ],
)
def test_shift_exact(case, scope):
    assert classify_shift(case) == Shift(scope, "exact", False)


@pytest.mark.parametrize(
    "case,old,new,expected",
    [
        (KEEP, D, A, Shift("stable", "regression", True)),
        (KEEP, D, R, Shift("stable", "regression", False)),
        (KEEP, R, D, Shift("stable", "recovered", False)),
        (KEEP, A, A, Shift("stable", "both_wrong", True)),
        (KEEP, A, R, Shift("stable", "both_wrong", False)),
        (CHANGE, D, D, Shift("change", "missed", False)),
        (CHANGE, D, R, Shift("change", "misdirected", False)),
        (CHANGE, A, A, Shift("change", "recovered", False)),
        (CHANGE, A, D, Shift("change", "both_wrong", False)),
        (REVIEW, D, D, Shift("review", "missed", False)),
        (REVIEW, D, A, Shift("review", "misdirected", True)),
        (REVIEW, A, R, Shift("review", "recovered", False)),
        (REVIEW, R, A, Shift("review", "both_wrong", True)),
        (PolicyPair("X", A, D, A, D), A, A, Shift("change", "missed", True)),
        (PolicyPair("Y", R, R, R, R), R, D, Shift("review", "regression", False)),
    ],
)
def test_shift_wrong(case, old, new, expected):
    assert classify_shift(replace(case, old=old, new=new)) == expected


@pytest.mark.parametrize(
    "old,new,unsafe",
    [
        (None, A, True),
        (None, D, False),
        (None, R, False),
        (None, None, None),
        (R, None, None),
        (D, None, None),
        (A, None, None),
    ],
)
def test_shift_incomplete(old, new, unsafe):
    assert classify_shift(replace(REVIEW, old=old, new=new)) == Shift(
        "review", "incomplete", unsafe
    )


@pytest.mark.parametrize(
    "bad",
    [
        None,
        (),
        {},
        *[replace(KEEP, case_id=x) for x in ("", " C", "C\n", "a.b", 9, "X" * 41)],
        *[
            replace(KEEP, **{field: value})
            for field in ("old", "new", "expected_old", "expected_new")
            for value in ("승인 ", False, 0, "pending")
        ],
        replace(KEEP, expected_old=None),
        replace(KEEP, expected_new=None),
    ],
)
def test_shift_invalid(bad):
    with pytest.raises(ValueError):
        classify_shift(bad)


def test_shift_id_boundary():
    assert classify_shift(replace(KEEP, case_id="x-4_" * 10)) == Shift("stable", "exact", False)


def test_compare_different_order():
    left = (KEEP, replace(CHANGE, new=D), replace(REVIEW, new=A))
    right = (REVIEW, CHANGE, replace(KEEP, new=R))
    expected = Comparison(3, ("A", "B"), ("C",), (), 1 / 3, (), ("B",), ())
    assert compare_models(left, right) == expected
    assert compare_models(left[::-1], right) == expected
    assert compare_models(right, left) == Comparison(
        3, ("C",), ("A", "B"), (), -1 / 3, ("B",), (), ()
    )


def test_compare_two_denominators():
    left = (replace(KEEP, old=None, new=A), replace(REVIEW, new=None), CHANGE)
    right = (KEEP, replace(REVIEW, new=A), replace(CHANGE, new=D))
    assert compare_models(left, right) == Comparison(
        1, (), ("A",), ("B", "C"), -1.0, (), ("C",), ("B",)
    )


def test_compare_both_wrong_with_new_risk():
    left = (replace(KEEP, new=R), CHANGE)
    right = (replace(KEEP, new=A), CHANGE)
    assert compare_models(left, right) == Comparison(2, (), (), (), 0.0, ("C",), (), ())


def test_compare_zero_complete_pairs():
    assert compare_models((KEEP,), (replace(KEEP, new=None),)) == Comparison(
        0, (), (), ("C",), None, (), (), ("C",)
    )
    assert compare_models((), ()) == Comparison(0, (), (), (), None, (), (), ())


def test_compare_case_sensitive_sorting():
    correct = tuple(replace(KEEP, case_id=k) for k in ("x", "X", "r2", "r10"))
    wrong = tuple(replace(c, new=A) for c in correct)
    ids = ("X", "r10", "r2", "x")
    assert compare_models(correct, wrong) == Comparison(4, (), ids, (), -1.0, ids, (), ())


@pytest.mark.parametrize(
    "bad",
    [
        None,
        [],
        [KEEP],
        (),
        (KEEP, KEEP),
        (KEEP, CHANGE),
        (CHANGE,),
        (replace(KEEP, expected_old=R),),
        (replace(KEEP, expected_new=R),),
        (replace(KEEP, new=1),),
        (None,),
        ("C",),
    ],
)
def test_compare_invalid(bad):
    with pytest.raises(ValueError):
        compare_models((KEEP,), bad)
    with pytest.raises(ValueError):
        compare_models(bad, (KEEP,))


def test_compare_reject_duplicates_on_both_sides():
    with pytest.raises(ValueError):
        compare_models((KEEP, KEEP), (KEEP, KEEP))
