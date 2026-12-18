import pytest
from consistency import Consistency, Trial, analyze_consistency
from consistency_demo import CASES, TRIALS


def run(n, decision="승인", status="pass", key="A"):
    return Trial(key, n, decision, status)


@pytest.mark.parametrize(
    "ids,rows,k,expected",
    [
        (CASES, TRIALS, 3, Consistency(4, 1, 1, 2, 0.25, 5, 1, 0.2)),
        ((), (), 3, Consistency(0, 0, 0, 0, None, 0, 0, None)),
        (("A", "B"), (), 5, Consistency(2, 0, 0, 2, 0, 0, 0, None)),
        (("A",), (run(3, "거절"), run(1)), 3, Consistency(1, 0, 0, 1, 0, 0, 0, None)),
        (
            ("A",),
            (run(1), run(2, None, "unknown"), run(3, "거절", "fail")),
            3,
            Consistency(1, 0, 1, 0, 0, 0, 0, None),
        ),
        (
            ("A",),
            (run(1), run(2, "검토", "unknown"), run(3)),
            3,
            Consistency(1, 0, 0, 1, 0, 2, 2, 1),
        ),
        (("A",), (run(1), run(2, "거절", "fail")), 3, Consistency(1, 0, 1, 0, 0, 1, 1, 1)),
        (
            (" A ",),
            (run(2), run(1, key=" A"), run(3, key="A ")),
            3,
            Consistency(1, 1, 0, 0, 1, 2, 0, 0),
        ),
        (
            ("A", "a"),
            (run(1), run(2), run(3), run(2, key="a"), run(3, "거절", "fail", "a")),
            3,
            Consistency(2, 1, 1, 0, 0.5, 3, 1, 1 / 3),
        ),
        (
            ("A",),
            (run(4), run(2, "거절", "fail"), run(3), run(5), run(1)),
            5,
            Consistency(1, 0, 1, 0, 0, 4, 2, 0.5),
        ),
        (
            ("A",),
            (run(2, "거절", "pass"), run(3, "거절", "pass"), run(1, "거절", "pass")),
            3,
            Consistency(1, 1, 0, 0, 1, 2, 0, 0),
        ),
        (
            ("A",),
            (run(1), run(2, "승인", "unknown"), run(3)),
            3,
            Consistency(1, 0, 0, 1, 0, 2, 0, 0),
        ),
    ],
)
def test_metrics(ids, rows, k, expected):
    result = analyze_consistency(ids, rows, k)
    assert isinstance(result, Consistency)
    for name in ("cases", "all_pass", "failed", "incomplete", "comparable", "flips"):
        assert type(getattr(result, name)) is int
        assert getattr(result, name) == getattr(expected, name)
    for name in ("pass_k", "flip_rate"):
        value, target = getattr(result, name), getattr(expected, name)
        if target is None:
            assert value is None
        else:
            assert value == pytest.approx(target)


@pytest.mark.parametrize("k", [True, 0, 1, 2, 4, 6, "3", 3.0, None])
def test_invalid_k_even_if_empty(k):
    with pytest.raises(ValueError):
        analyze_consistency((), (), k)


@pytest.mark.parametrize("ids", [("A", "A"), ("A", " A "), ("",), (" \t",), (1,), (None,)])
def test_invalid_plan(ids):
    with pytest.raises(ValueError):
        analyze_consistency(ids, (), 3)


@pytest.mark.parametrize(
    "row",
    [
        run(1),
        run(1, "거절", "fail", " A "),
        run(2, key="B"),
        run(2, key=" "),
        run(2, key=None),
        run(True),
        run(False),
        run(0),
        run(-1),
        run(4),
        run(2.0),
        run("2"),
        run(None),
        run(2, ""),
        run(2, "보류"),
        run(2, None),
        run(2, None, "fail"),
        run(2, False),
        run(2, status="PASS"),
        run(2, status=None),
        run(2, status=True),
    ],
)
def test_bad_row_even_after_failure(row):
    with pytest.raises(ValueError):
        analyze_consistency(("A",), (run(1, status="fail"), row), 3)


def test_unscheduled_run_in_empty_plan():
    with pytest.raises(ValueError):
        analyze_consistency((), (run(1),), 3)
