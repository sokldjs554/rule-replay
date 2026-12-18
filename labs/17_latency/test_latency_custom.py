from latency import Latency, Timing, compare_latency


def test_crossed_speeds():
    baseline = (100, 200, 300)
    candidate = (300, 100, 200)
    rows = tuple(
        Timing("R10", repeat, arm, value)
        for arm, times in (("B", baseline), ("E", candidate))
        for repeat, value in enumerate(times)
    )
    assert sorted(baseline) == sorted(candidate)
    assert compare_latency(("R10",), rows, 3) == Latency(3, 3, 0, 2, 0, 1, -100, 200, 200)


def test_missing_repeat_is_not_repaired_by_other_case():
    rows = (
        Timing("R10", 0, "B", 120),
        Timing("R15", 0, "E", 80),
        Timing("R10", 1, "E", 90),
        Timing("R10", 1, "B", 100),
    )
    cases = ("R10", "R15")
    expected = Latency(6, 1, 5, 1, 0, 0, -10, -10, -10)
    assert compare_latency(cases, rows, 3) == expected
    assert compare_latency(cases, rows[::-1], 3) == expected
