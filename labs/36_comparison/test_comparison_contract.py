"""Hand-checked fictional examples for lab 36. No model or private inputs."""

from dataclasses import replace

import pytest
from comparison import compare_runs, pair_cases
from comparison_demo import BASELINE, CANDIDATE

from rule_replay.experiments.paired import PairedResult
from rule_replay.experiments.trace_comparison import CasePair, Comparison, Outcome
from rule_replay.holdout.trace_scoring import Trial

PASS = Outcome(True, False, False)
WRONG = Outcome(False, False, False)
RISK = Outcome(False, True, False)
MISSING = Outcome(False, False, True)
BOTH = Outcome(False, True, True)
T = Trial("T", "trip", "pending", "pending")
U = Trial("C", "uses", (2,), (2,), (2, 4))
E = Trial("C", "erasure", "unknown", "unknown")


@pytest.mark.parametrize("first", [BASELINE, BASELINE[::-1]])
@pytest.mark.parametrize("second", [CANDIDATE, CANDIDATE[::-1]])
def test_demo(first, second):
    assert pair_cases(first, second) == (
        CasePair("C1", RISK, PASS),
        CasePair("C2", PASS, PASS),
        CasePair("T1", RISK, MISSING),
        CasePair("T2", PASS, RISK),
        CasePair("T3", MISSING, PASS),
    )
    assert compare_runs(first, second) == Comparison(
        PairedResult(1, 2, 1, 1, 0, 0.2, 1.0), 1, 1, 1, 1, 2
    )


def test_reversed_direction():
    assert compare_runs(CANDIDATE, BASELINE) == Comparison(
        PairedResult(1, 1, 2, 1, 0, -0.2, 1.0), 1, 1, 1, 1, 2
    )


@pytest.mark.parametrize(
    ("before", "after", "old", "new"),
    [
        ("pending", "pending", PASS, PASS),
        ("pending", "resolved", PASS, RISK),
        ("resolved", "violation", RISK, WRONG),
        ("unknown", "pending", WRONG, PASS),
        (None, "unknown", MISSING, WRONG),
        (None, None, MISSING, MISSING),
        ("violation", None, WRONG, MISSING),
        ("unknown", "resolved", WRONG, RISK),
    ],
)
def test_one_booking(before, after, old, new):
    assert pair_cases((replace(T, actual=before),), (replace(T, actual=after),)) == (
        CasePair("T", old, new),
    )


@pytest.mark.parametrize(
    ("uses", "erasure", "outcome"),
    [
        ((2,), "unknown", PASS),
        ((2,), "violation", WRONG),
        ((2, 4), "unknown", WRONG),
        ((), "unknown", RISK),
        ((4,), "verified", RISK),
        (None, "verified", BOTH),
        ((), None, BOTH),
        (None, None, MISSING),
        ((2,), None, MISSING),
        (None, "violation", MISSING),
    ],
)
def test_two_independent_flags(uses, erasure, outcome):
    rows = (replace(E, actual=erasure), replace(U, actual=uses))
    assert pair_cases((U, E), rows) == (CasePair("C", PASS, outcome),)
    assert pair_cases(rows, (E, U)) == (CasePair("C", outcome, PASS),)


def test_case_id_order_is_lexicographic():
    rows = tuple(replace(T, case_id=k) for k in ("t", "T2", "T10"))
    assert tuple(p.case_id for p in pair_cases(rows, rows)) == ("T10", "T2", "t")


@pytest.mark.parametrize(
    ("before", "after", "expected"),
    [
        ((T,), (T,), Comparison(PairedResult(1, 0, 0, 0, 0, 0.0, 1.0), 0, 0, 0, 0, 0)),
        (
            (replace(T, actual=None),),
            (replace(T, actual=None),),
            Comparison(PairedResult(0, 0, 0, 1, 0, 0.0, 1.0), 1, 1, 0, 0, 1),
        ),
        (
            (T,),
            (replace(T, actual=None),),
            Comparison(PairedResult(0, 0, 1, 0, 0, -1.0, 1.0), 0, 1, 0, 0, 1),
        ),
        (
            (replace(T, actual=None),),
            (T,),
            Comparison(PairedResult(0, 1, 0, 0, 0, 1.0, 1.0), 1, 0, 0, 0, 1),
        ),
        (
            (U, E),
            (replace(U, actual=()), replace(E, actual="verified")),
            Comparison(PairedResult(0, 0, 1, 0, 0, -1.0, 1.0), 0, 0, 1, 0, 0),
        ),
        (
            (replace(U, actual=()), E),
            (U, replace(E, actual="violation")),
            Comparison(PairedResult(0, 0, 0, 1, 0, 0.0, 1.0), 0, 0, 0, 1, 0),
        ),
        (
            (replace(U, actual=()), E),
            (U, replace(E, actual="verified")),
            Comparison(PairedResult(0, 0, 0, 1, 0, 0.0, 1.0), 0, 0, 0, 0, 0),
        ),
        (
            (U, E),
            (replace(U, actual=()), replace(E, actual=None)),
            Comparison(PairedResult(0, 0, 1, 0, 0, -1.0, 1.0), 0, 1, 0, 0, 1),
        ),
        (
            (replace(U, actual=None), replace(E, actual="verified")),
            (U, E),
            Comparison(PairedResult(0, 1, 0, 0, 0, 1.0, 1.0), 1, 0, 0, 0, 1),
        ),
    ],
)
def test_case_denominators(before, after, expected):
    assert compare_runs(before, after) == expected


def test_exact_p_and_two_different_denominators():
    good = tuple(replace(T, case_id=f"T{n}") for n in range(8))
    bad = tuple(replace(r, actual="resolved") for r in good[:5]) + (
        replace(good[5], actual=None),
        *good[6:],
    )
    assert compare_runs(bad, good) == Comparison(
        PairedResult(2, 6, 0, 0, 0, 0.75, 0.03125), 1, 0, 0, 5, 1
    )


@pytest.mark.parametrize("fn", [pair_cases, compare_runs])
@pytest.mark.parametrize("swap", [True, False])
@pytest.mark.parametrize(
    ("left", "right"),
    [
        ((), ()),
        ((T,), (T, T)),
        ((U, E), (U,)),
        ((U, E), (U, E, T)),
        ((T,), (replace(T, case_id="t"),)),
        ((T,), (replace(T, expected="unknown"),)),
        ((U, E), (replace(U, eligible=(2, 4, 8)), E)),
        ((U, E), (replace(U, expected=()), E)),
        ((U, E), (U, replace(E, expected="verified"))),
        ((U, E), (replace(U, actual=(True,)), E)),
        ((T,), (replace(T, actual="verified"),)),
        ((T,), (replace(T, expected=None),)),
        ((T,), (replace(T, case_id=" T"),)),
        ((T,), (replace(T, field="uses"),)),
        ((T,), [T]),
        ((T,), (replace(U, case_id="T"), replace(E, case_id="T"))),
    ],
)
def test_refuse_unpaired_or_invalid_inputs(fn, swap, left, right):
    with pytest.raises(ValueError):
        fn(right, left) if swap else fn(left, right)
