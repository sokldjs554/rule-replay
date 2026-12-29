import pytest
from influence import assess
from influence_inputs import Impact, Stability, Trial

A = Trial("1", "A", False, True)
B = Trial("2", "B", False, True)
C = Trial("3", "C", True, False)


def test_remove_all_variants_and_keep_ties_in_denominator():
    trials = (B, A, Trial("4", "A", False, True), Trial("5", "B", False, False), C)
    expected = Stability(
        "fragile", (Impact("A", 3, 1, 1), Impact("B", 3, 2, 1), Impact("C", 4, 3, 0))
    )
    assert assess(trials) == expected
    assert assess(trials[::-1]) == expected


def test_stable_with_two_cases():
    assert assess((B, A)) == Stability("robust", (Impact("A", 1, 1, 0), Impact("B", 1, 1, 0)))


def test_original_tie_takes_precedence():
    assert assess((A, C)) == Stability("no_gain", (Impact("A", 1, 0, 1), Impact("C", 1, 1, 0)))


def test_one_group():
    assert assess((A, Trial("2", "A", True, False))) == Stability("insufficient", ())


@pytest.mark.parametrize(
    "rows",
    [
        (),
        None,
        [A],
        (A, None),
        (A, A),
        (A, Trial("1", "B", True, True)),
        (Trial("", "A", True, False),),
        (Trial(" 1", "A", True, True),),
        (Trial(1, "A", False, True),),
        (Trial("1", "A ", False, True),),
        (Trial("1", "", False, True),),
        (Trial("1", None, False, True),),
        (Trial("1", "A", 0, True),),
        (Trial("1", "A", False, 1),),
    ],
)
def test_reject_invalid_before_scoring(rows):
    with pytest.raises(ValueError):
        assess(rows)
