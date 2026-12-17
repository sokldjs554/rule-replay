from paired import Pair, PairedResult, compare_pairs


def test_swapping_arms():
    rows = (
        Pair("A", True, True),
        Pair("B", False, True),
        Pair("C", False, True),
        Pair("D", False, True),
        Pair("E", True, False),
        Pair("F", False, False),
    )
    swapped = tuple(Pair(row.family, row.candidate, row.baseline) for row in rows)
    assert compare_pairs(rows) == PairedResult(1, 3, 1, 1, 0, 1 / 3, 0.625)
    assert compare_pairs(swapped) == PairedResult(1, 1, 3, 1, 0, -1 / 3, 0.625)


def test_incomplete_does_not_dilute_effect():
    rows = (Pair("A", True, True), Pair("B", True, False), Pair("C", True, False))
    missing = (Pair("D", None, True), Pair("E", False, None), Pair("F", None, None))
    assert compare_pairs(rows) == PairedResult(1, 0, 2, 0, 0, -2 / 3, 0.5)
    assert compare_pairs(rows + missing) == PairedResult(1, 0, 2, 0, 3, -2 / 3, 0.5)
