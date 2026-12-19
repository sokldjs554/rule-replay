"""공개 검증. 작은 입력을 사용하며 서버를 실행하지 않는다."""

from dataclasses import FrozenInstanceError, replace

import pytest
from load_stats import Attempt, LoadStats, summarize

SECOND = 1_000_000
A = Attempt(1, 1, 0, 100_000, 202, 200_000, 400_000)
B = Attempt(2, 1, 10_000, 150_000, 202, 400_000, SECOND)
C = Attempt(3, 1, 800_000, 810_000, 429, -1, -1)


def test_worked_example_and_order():
    rows = (A, B, C)
    before = tuple(replace(r) for r in rows)
    expected = LoadStats(3, 2, 1, 1, 1, 0, 0, 1.0, 1 / 3, 0.0, 2, 150_000, None)
    assert summarize(rows, clients=3, window_us=SECOND) == expected
    assert summarize(rows[::-1], clients=3, window_us=SECOND) == expected
    assert rows == before


def test_zero_wait_is_empty():
    instant = replace(A, worker_us=100_000)
    assert summarize((instant,), clients=1, window_us=SECOND) == LoadStats(
        1, 1, 1, 0, 0, 0, 0, 1.0, 0.0, 0.0, 0, None, None
    )


@pytest.mark.parametrize("t,done", [(SECOND - 1, 1), (SECOND, 0), (SECOND + 1, 0)])
def test_finish_boundary(t, done):
    result = summarize((replace(A, finish_us=t),), clients=1, window_us=SECOND)
    assert (result.completed, result.drained) == (done, 1 - done)
    assert result.accepted == 1 and result.error_rate == 0.0


def test_rate_uses_fixed_fractional_seconds():
    result = summarize((A, B), clients=2, window_us=1_500_000)
    assert result.completed_rps == 4 / 3


def test_response_at_or_after_end():
    rows = (
        Attempt(1, 1, 0, 90, 202, 110, 150),
        Attempt(2, 1, 10, 100, 202, 160, 200),
        Attempt(3, 1, 20, 110, 202, 210, 240),
    )
    result = summarize(rows, clients=3, window_us=100)
    assert (result.accepted, result.drained, result.completed_rps) == (3, 3, 0.0)
    assert (result.peak_waiting, result.first_peak_us) == (1, 90)


def test_earliest_tied_peak():
    later = (Attempt(1, 2, 50, 60, 202, 75, 80), Attempt(2, 2, 55, 65, 202, 80, 90))
    earlier = (Attempt(1, 1, 0, 5, 202, 10, 20), Attempt(2, 1, 1, 5, 202, 20, 25))
    result = summarize(later + earlier, clients=2, window_us=100)
    assert (result.peak_waiting, result.first_peak_us) == (2, 5)


def test_time_zero_is_a_valid_peak():
    result = summarize((Attempt(1, 1, 0, 0, 202, 10, 20),), clients=1, window_us=20)
    assert result.peak_waiting == 1 and result.first_peak_us == 0


def test_sparse_large_timestamps_do_not_require_a_dense_timeline():
    t = 10**12 + 3
    result = summarize((Attempt(1, 1, t, t + 2, 202, t + 7, t + 9),), clients=1, window_us=t + 8)
    assert (result.first_peak_us, result.peak_waiting) == (t + 2, 1)


@pytest.mark.parametrize("code", [500, 502, 503, 599])
def test_http_error_denominator_excludes_transport_errors(code):
    rows = (A, C, replace(C, client=4, status=code), replace(C, client=5, status=0))
    result = summarize(rows, clients=20, window_us=SECOND)
    assert result == LoadStats(4, 1, 1, 0, 1, 1, 1, 1.0, 0.75, 1 / 3, 1, 100_000, False)


def test_only_transport_failures():
    result = summarize((replace(C, status=0),), clients=20, window_us=SECOND)
    assert result == LoadStats(1, 0, 0, 0, 0, 0, 1, 0.0, 1.0, None, 0, None, None)


@pytest.mark.parametrize(
    "clients,goal", [(1, None), (5, None), (20, True), (50, None), (100, None)]
)
def test_429_is_an_http_response_but_not_a_server_error(clients, goal):
    result = summarize((replace(C, client=1),), clients=clients, window_us=SECOND)
    assert result.server_error_rate == 0.0
    assert result.error_rate == 1.0
    assert result.meets_target is goal


@pytest.mark.parametrize("n,goal", [(99, False), (100, False), (101, True)])
def test_server_error_target_is_strict(n, goal):
    rows = tuple(
        Attempt(1, i, i * 10, i * 10 + 1, 202, i * 10 + 2, i * 10 + 3) for i in range(1, n)
    )
    error = Attempt(1, n, n * 10, n * 10 + 1, 503, -1, -1)
    result = summarize(rows + (error,), clients=20, window_us=SECOND)
    assert result.server_error_rate == 1 / n
    assert result.meets_target is goal


@pytest.mark.parametrize("field", ["clients", "window_us"])
@pytest.mark.parametrize("bad", [0, -1, True, False, 1.0, "1", None])
def test_bad_plan(field, bad):
    plan = dict(clients=1, window_us=SECOND)
    plan[field] = bad
    with pytest.raises(ValueError):
        summarize((A,), **plan)


@pytest.mark.parametrize("rows", [(), (A, A), (A, replace(A, finish_us=600000)), (B,)])
def test_empty_duplicate_or_foreign_client(rows):
    with pytest.raises(ValueError):
        summarize(rows, clients=1, window_us=SECOND)


@pytest.mark.parametrize("t", [SECOND, SECOND + 1])
def test_start_outside_window(t):
    with pytest.raises(ValueError):
        summarize((Attempt(1, 1, t, t + 1, 429, -1, -1),), clients=1, window_us=SECOND)


def test_types_and_no_required_sequence_continuity():
    result = summarize((replace(A, sequence=20),), clients=20, window_us=SECOND)
    assert isinstance(result, LoadStats)
    for name in (
        "attempts",
        "accepted",
        "completed",
        "drained",
        "throttled",
        "server_errors",
        "transport_errors",
        "peak_waiting",
        "first_peak_us",
    ):
        assert type(getattr(result, name)) is int
    for name in ("completed_rps", "error_rate", "server_error_rate"):
        assert type(getattr(result, name)) is float
    assert result.meets_target is True
    with pytest.raises(FrozenInstanceError):
        result.completed = 3
