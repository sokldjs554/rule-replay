"""전체 손실 우세와 특정 주문에 집중된 개선을 구분한다."""

from influence import assess
from influence_inputs import Impact, Stability, Trial


def test_more_losses_than_gains():
    rows = (
        Trial("1", "C", True, False),
        Trial("2", "B", False, True),
        Trial("3", "A", True, False),
        Trial("4", "C", False, False),
    )
    assert assess(rows) == Stability(
        "no_gain",
        (Impact("A", 3, 1, 1), Impact("B", 3, 0, 2), Impact("C", 2, 1, 1)),
    )


def test_improvement_disappears_after_one_case_is_removed():
    rows = (
        Trial("1", "B", False, True),
        Trial("2", "A", True, False),
        Trial("3", "C", True, True),
        Trial("4", "B", False, True),
    )
    assert assess(rows) == Stability(
        "fragile",
        (Impact("A", 3, 2, 0), Impact("B", 2, 0, 1), Impact("C", 3, 2, 1)),
    )
