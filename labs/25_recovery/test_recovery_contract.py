"""Public examples. All durations are integer microseconds from the fault."""

from dataclasses import FrozenInstanceError

import pytest
from recovery_stats import TARGET_US, Observation, RecoveryStats, summarize


def row(number=1, **changes):
    data = dict(
        fault="crash",
        number=number,
        detected_us=5,
        checked_us=10,
        tickets=1,
        results=1,
        state="completed",
    )
    return Observation(**(data | changes))


@pytest.mark.parametrize("fault", ["crash", "disconnect", "timeout", "duplicate"])
def test_one_trial(fault):
    assert summarize((row(fault=fault),)) == RecoveryStats(1, 1, 0, 5, 10, 5, None)


def test_zero_is_a_duration():
    assert summarize((row(detected_us=0, checked_us=0),)) == RecoveryStats(1, 1, 0, 0, 0, 0, None)


def test_example_and_order():
    rows = (
        row(4, detected_us=10, checked_us=40),
        row(2, detected_us=20, checked_us=90),
        row(8, detected_us=100, checked_us=120, state="failed", tickets=0, results=0),
    )
    before = tuple(r.model_dump() for r in rows)
    expected = RecoveryStats(3, 2, 0, 100, 90, 70, None)
    assert summarize(rows) == summarize(rows[::-1]) == expected
    assert before == tuple(r.model_dump() for r in rows)


@pytest.mark.parametrize(
    "size,rank", [(1, 1), (2, 2), (18, 18), (19, 19), (20, 19), (21, 20), (29, 28), (30, 29)]
)
def test_nearest_rank_for_each_series(size, rank):
    rows = tuple(row(i, detected_us=i, checked_us=3 * i) for i in range(size, 0, -1))
    assert summarize(rows) == RecoveryStats(
        size, size, 0, rank, 3 * rank, 2 * rank, True if size == 30 else None
    )


@pytest.mark.parametrize("value", [0, 1, 2, 5, 10, 99, 1_000_000_000])
def test_tied_durations_are_distinct_trials(value):
    rows = tuple(row(i, detected_us=value, checked_us=value) for i in range(1, 31))
    assert summarize(rows) == RecoveryStats(30, 30, 0, value, value, 0, value <= TARGET_US)


@pytest.mark.parametrize(
    "change,extra",
    [
        (dict(state="failed"), 0),
        (dict(state="unknown"), 0),
        (dict(tickets=0), 0),
        (dict(results=0), 0),
        (dict(results=2), 0),
        (dict(tickets=2), 1),
        (dict(tickets=4, results=2), 3),
        (dict(state="failed", tickets=3, results=0), 2),
    ],
)
def test_no_verified_sample(change, extra):
    assert summarize((row(**change),)) == RecoveryStats(1, 0, extra, 5, None, None, None)


def test_independent_denominators():
    valid = tuple(row(i, detected_us=i, checked_us=10 * i) for i in range(1, 21))
    invalid = tuple(row(i, detected_us=i, checked_us=500, results=0) for i in range(21, 31))
    assert summarize(valid + invalid) == RecoveryStats(30, 20, 0, 29, 190, 171, False)


def test_accumulate_extra_tickets_even_when_not_confirmed():
    rows = (row(1, tickets=0), row(2, tickets=4), row(3, tickets=3, state="unknown"))
    assert summarize(rows) == RecoveryStats(3, 0, 5, 5, None, None, None)


@pytest.mark.parametrize(
    "change",
    [
        dict(state="failed"),
        dict(state="unknown"),
        dict(results=0),
        dict(results=2),
        dict(tickets=0),
    ],
)
def test_full_set_must_be_verified(change):
    rows = tuple(row(i) for i in range(1, 30)) + (row(30, **change),)
    assert summarize(rows) == RecoveryStats(30, 29, 0, 5, 10, 5, False)


@pytest.mark.parametrize("slow,expected", [(0, True), (1, True), (2, False), (30, False)])
def test_boundary_and_tail(slow, expected):
    rows = tuple(
        row(i, detected_us=1_000_000, checked_us=TARGET_US + int(i <= slow)) for i in range(1, 31)
    )
    result = summarize(rows)
    assert result.meets_target is expected
    assert result.recovery_p95_us == TARGET_US + int(slow >= 2)


@pytest.mark.parametrize(
    "rows",
    [
        (),
        (row(), row()),
        (row(), row(1, checked_us=11)),
        (row(), row(2, fault="timeout")),
        (row(), row(1, fault="duplicate")),
    ],
)
def test_invalid_groups(rows):
    with pytest.raises(ValueError):
        summarize(rows)


def test_result_is_immutable_and_typed():
    result = summarize(tuple(row(i) for i in range(1, 31)))
    assert isinstance(result, RecoveryStats)
    for value in (
        result.trials,
        result.verified,
        result.duplicate_effects,
        result.detection_p95_us,
        result.recovery_p95_us,
        result.after_detection_p95_us,
    ):
        assert type(value) is int
    assert result.meets_target is True
    with pytest.raises(FrozenInstanceError):
        result.trials = 0
