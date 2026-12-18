from sensitivity import Effect, Sensitivity, analyze_sensitivity


def test_order_and_reviewer_symmetry():
    rows = (
        Effect("X", -1, 0, -1),
        Effect("Y", 0, 1, -1),
        Effect("Z", -1, -1, -1),
    )
    expected = Sensitivity(3, -2 / 3, -1, 0, 2)
    swapped = tuple(Effect(r.family, r.final, r.review_b, r.review_a) for r in rows)
    assert analyze_sensitivity(rows) == expected
    assert analyze_sensitivity(rows[::-1]) == expected
    assert analyze_sensitivity(swapped) == expected


def test_reversing_systems():
    rows = (
        Effect("P", 1, -1, 0),
        Effect("Q", 1, 1, 1),
        Effect("R", 1, 0, 1),
        Effect("S", 0, -1, 0),
    )
    reversed_rows = tuple(Effect(r.family, -r.final, -r.review_a, -r.review_b) for r in rows)
    assert analyze_sensitivity(rows) == Sensitivity(4, 0.75, -0.25, 0.75, 2)
    assert analyze_sensitivity(reversed_rows) == Sensitivity(4, -0.75, -0.75, 0.25, 2)
