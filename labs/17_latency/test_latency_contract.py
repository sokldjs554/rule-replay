import pytest
from latency import Latency, Timing, compare_latency


def pair(case, repeat, b, e):
    return (Timing(case, repeat, "B", b), Timing(case, repeat, "E", e))


@pytest.mark.parametrize(
    ("cases", "rows", "repeats", "expected"),
    [
        ((), (), 3, Latency(0, 0, 0, 0, 0, 0, None, None, None)),
        (("A", "B"), (), 5, Latency(10, 0, 10, 0, 0, 0, None, None, None)),
        (("A",), pair("A", 2, 0, 0), 3, Latency(3, 1, 2, 0, 1, 0, 0, 0, 0)),
        (("A",), pair("A", 0, 500, 1), 3, Latency(3, 1, 2, 1, 0, 0, -499, -499, -499)),
        (("A",), pair("A", 1, 0, 1), 3, Latency(3, 1, 2, 0, 0, 1, 1, 1, 1)),
        (
            (" A ",),
            pair(" A", 0, 1, None) + pair("A", 1, None, 0),
            3,
            Latency(3, 0, 3, 0, 0, 0, None, None, None),
        ),
        (
            ("A",),
            pair("A", 1, 30, 40) + pair("A", 0, 40, 10),
            3,
            Latency(3, 2, 1, 1, 0, 1, -30, 10, 10),
        ),
        (
            ("A",),
            pair("A", 0, 12, 4) + pair("A", 1, 9, 9) + pair("A", 2, 1, 8),
            3,
            Latency(3, 3, 0, 1, 1, 1, 0, 7, 7),
        ),
        (
            ("A", "a"),
            pair("a", 4, 2, 1) + pair("A", 4, 10, 100),
            5,
            Latency(10, 2, 8, 1, 0, 1, -1, 90, 90),
        ),
        (("A",), pair("A", 0, 10**21 + 1, 10**21), 3, Latency(3, 1, 2, 1, 0, 0, -1, -1, -1)),
        (
            ("A",),
            (Timing("A", 0, "B", 8), Timing("A", 1, "E", 9)),
            3,
            Latency(3, 0, 3, 0, 0, 0, None, None, None),
        ),
    ],
)
def test_groups(cases, rows, repeats, expected):
    result = compare_latency(cases, rows[::-1], repeats)
    assert result == expected
    assert all(type(x) is int for x in vars(result).values() if x is not None)


@pytest.mark.parametrize(
    ("count", "p50", "p95", "p99"),
    [(19, 10, 19, 19), (20, 10, 19, 20), (21, 11, 20, 21), (100, 50, 95, 99), (101, 51, 96, 100)],
)
def test_rank_boundaries(count, p50, p95, p99):
    cases = tuple(str(i) for i in range(21))
    rows = tuple(obs for n in range(count) for obs in pair(str(n // 5), n % 5, 0, n + 1))
    assert compare_latency(cases, rows[::-1], 5) == Latency(
        105, count, 105 - count, 0, 0, count, p50, p95, p99
    )


@pytest.mark.parametrize("count", [0, 1, 2, 4, 6, -3, 3.0, True, "3", None])
def test_invalid_count(count):
    with pytest.raises(ValueError):
        compare_latency((), (), count)


@pytest.mark.parametrize("cases", [(" ",), ("X", " X "), (None,), (1,), ("",)])
def test_invalid_cases(cases):
    with pytest.raises(ValueError):
        compare_latency(cases, (), 3)


@pytest.mark.parametrize(
    "rows",
    [(Timing(bad, 0, "B", 3),) for bad in ("", " ", "x", 1, None)]
    + [(Timing("X", bad, "B", 3),) for bad in (-1, 3, True, 1.0, None, "1")]
    + [(Timing("X", 0, bad, 3),) for bad in ("A", "b", " E", None, 1)]
    + [(Timing("X", 0, "E", bad),) for bad in (-1, True, False, 1.0, "3")]
    + [(Timing("X", 0, "E", None), Timing(" X ", 0, "E", 1)), (Timing("X", 0, "B", 1),) * 2],
)
def test_invalid_rows(rows):
    with pytest.raises(ValueError):
        compare_latency(("X",), rows, 3)
