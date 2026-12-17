"""Independent expected values for the two-sided exact test."""

import pytest
from paired import Pair, PairedResult, compare_pairs


@pytest.mark.parametrize(
    "rows, expected",
    [
        ((), PairedResult(0, 0, 0, 0, 0, None, None)),
        (((None, True), (False, None), (None, None)), PairedResult(0, 0, 0, 0, 3, None, None)),
        (((True, True), (False, False)), PairedResult(1, 0, 0, 1, 0, 0.0, 1.0)),
        (((False, True),), PairedResult(0, 1, 0, 0, 0, 1.0, 1.0)),
        (((True, False),), PairedResult(0, 0, 1, 0, 0, -1.0, 1.0)),
        (((False, True), (True, False)), PairedResult(0, 1, 1, 0, 0, 0.0, 1.0)),
        (((True, False),) * 5, PairedResult(0, 0, 5, 0, 0, -1.0, 0.0625)),
        (((False, True),) * 6, PairedResult(0, 6, 0, 0, 0, 1.0, 0.03125)),
        (
            ((True, True), (False, False), (None, False), (True, None))
            + ((False, True),) * 5
            + ((True, False),),
            PairedResult(1, 5, 1, 1, 2, 0.5, 0.21875),
        ),
        (
            ((False, True),) * 2 + ((True, False),) * 6 + ((True, True),) * 2,
            PairedResult(2, 2, 6, 0, 0, -0.4, 0.2890625),
        ),
        (((True, False),) * 2 + ((False, True),) * 3, PairedResult(0, 3, 2, 0, 0, 0.2, 1.0)),
        (((False, True),) * 25, PairedResult(0, 25, 0, 0, 0, 1.0, 1 / 16777216)),
    ],
    ids=[
        "empty",
        "all-incomplete",
        "no-change",
        "one-win",
        "one-loss",
        "even",
        "five-losses",
        "six-wins",
        "mixed",
        "negative",
        "odd",
        "all-locked",
    ],
)
def test_counts_and_exact_probability(rows, expected):
    result = compare_pairs(tuple(Pair(f"F{i}", *row) for i, row in enumerate(rows)))
    assert isinstance(result, PairedResult)
    assert (
        result.both_pass,
        result.improved,
        result.regressed,
        result.both_fail,
        result.incomplete,
    ) == (
        expected.both_pass,
        expected.improved,
        expected.regressed,
        expected.both_fail,
        expected.incomplete,
    )
    for observed, wanted in ((result.delta, expected.delta), (result.p_exact, expected.p_exact)):
        if wanted is None:
            assert observed is None
        else:
            assert observed == pytest.approx(wanted, abs=1e-12)


@pytest.mark.parametrize(
    "rows",
    [
        (Pair("", True, False),),
        (Pair("   ", None, None),),
        (Pair("A", True, True), Pair("A", False, True)),
        (Pair("A", None, None), Pair(" A ", True, True)),
        (Pair("B", 1, True),),
        (Pair("C", None, 0),),
        (Pair("D", "pass", None),),
        (Pair(1, True, True),),
    ],
    ids=[
        "blank",
        "spaces",
        "duplicate",
        "trim-before-check",
        "one",
        "zero",
        "invalid-incomplete",
        "non-text",
    ],
)
def test_invalid_inputs(rows):
    with pytest.raises(ValueError):
        compare_pairs(rows)


def test_family_keys_are_case_sensitive():
    assert compare_pairs((Pair("a", True, False), Pair("A", True, True))) == PairedResult(
        1, 0, 1, 0, 0, -0.5, 1.0
    )
