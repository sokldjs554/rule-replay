"""공개 검증. 저장된 측정값과 독립적인 소규모 입력을 사용한다."""

from dataclasses import FrozenInstanceError, replace

import pytest
from tail_latency import Latency, RoundStats, Sample, summarize

ONE = Sample(1, 1, 30, 5, 100)


def test_single():
    assert summarize((ONE,), rounds=1, per_round=1) == (
        RoundStats(1, Latency(30, 30, 30), Latency(5, 5, 5), Latency(100, 100, 100), True),
    )


def test_each_column_has_its_own_order():
    rows = (Sample(1, 2, 30, 5, 100), Sample(1, 1, 20, 9, 110))
    assert summarize(rows, rounds=1, per_round=2) == (
        RoundStats(1, Latency(20, 30, 30), Latency(5, 9, 9), Latency(100, 110, 110), True),
    )


def test_independent_rounds_sorted_by_id():
    rows = (Sample(2, 1, 0, 0, 0), ONE, Sample(1, 2, 30, 5, 100), Sample(2, 2, 0, 0, 0))
    before = tuple(replace(r) for r in rows)
    zero = Latency(0, 0, 0)
    expected = (
        RoundStats(1, Latency(30, 30, 30), Latency(5, 5, 5), Latency(100, 100, 100), True),
        RoundStats(2, zero, zero, zero, True),
    )
    assert summarize(rows, rounds=2, per_round=2) == expected
    assert summarize(rows[::-1], rounds=2, per_round=2) == expected
    assert rows == before


def test_uneven_percentile_ranks_and_largest_rank():
    rows = tuple(Sample(1, i, i, 0, 50) for i in range(1, 22))
    assert summarize(rows, rounds=1, per_round=21)[0].submit == Latency(11, 20, 21)


def test_hundred_and_one():
    rows = tuple(Sample(1, i, i, 0, 150) for i in range(1, 102))
    assert summarize(rows, rounds=1, per_round=101)[0].submit == Latency(51, 96, 100)


@pytest.mark.parametrize(
    "p95,p99,ok",
    [
        (300000, 800000, True),
        (300001, 800000, False),
        (300000, 800001, False),
        (400000, 900000, False),
    ],
)
def test_submit_only_and_inclusive_targets(p95, p99, ok):
    times = [1] * 94 + [p95] * 4 + [p99, 5_000_000]
    rows = tuple(Sample(1, i, value, 900000, 8_000_000) for i, value in enumerate(times, 1))
    result = summarize(rows, rounds=1, per_round=100)[0]
    assert result.submit == Latency(1, p95, p99)
    assert result.meets_target is ok


@pytest.mark.parametrize("field", ["rounds", "per_round"])
@pytest.mark.parametrize("bad", [True, False, 0, -1, 1.0, "1", None])
def test_bad_plan(field, bad):
    plan = dict(rounds=1, per_round=1)
    plan[field] = bad
    with pytest.raises(ValueError):
        summarize((ONE,), **plan)


@pytest.mark.parametrize("field", ["round", "sequence"])
@pytest.mark.parametrize("bad", [0, 2, True, 1.0, "1", None])
def test_bad_index(field, bad):
    with pytest.raises(ValueError):
        summarize((replace(ONE, **{field: bad}),), rounds=1, per_round=1)


@pytest.mark.parametrize("field", ["submit_us", "status_us", "completion_us"])
@pytest.mark.parametrize("bad", [-1, True, False, 200.0, "1", None])
def test_bad_time(field, bad):
    with pytest.raises(ValueError):
        summarize((replace(ONE, **{field: bad}),), rounds=1, per_round=1)


def test_sequential_requests_cannot_overlap():
    with pytest.raises(ValueError):
        summarize((replace(ONE, completion_us=34),), rounds=1, per_round=1)


@pytest.mark.parametrize(
    "rows",
    [
        (),
        (ONE,),
        (ONE, ONE),
        (ONE, replace(ONE, submit_us=10)),
        (ONE, replace(ONE, sequence=2), replace(ONE, sequence=3)),
    ],
)
def test_missing_duplicate_or_extra(rows):
    with pytest.raises(ValueError):
        summarize(rows, rounds=1, per_round=2)


def test_same_number_of_rows_wrong_round_assignment():
    with pytest.raises(ValueError):
        summarize((ONE, replace(ONE, sequence=2)), rounds=2, per_round=1)


def test_large_exact_times_and_types():
    value = 2**53 + 1
    result = summarize((Sample(1, 1, value, 0, value),), rounds=1, per_round=1)
    assert isinstance(result, tuple)
    row = result[0]
    assert isinstance(row, RoundStats)
    assert type(row.round_id) is int and row.round_id == 1
    assert row.meets_target is False
    for dist in (row.submit, row.status, row.completion):
        assert isinstance(dist, Latency)
        assert all(type(t) is int for t in (dist.p50_us, dist.p95_us, dist.p99_us))
    assert row.submit == row.completion == Latency(value, value, value)
    with pytest.raises(FrozenInstanceError):
        row.submit.p95_us = 7
