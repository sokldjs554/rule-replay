from load_stats import Attempt, summarize


def test_same_instant_does_not_create_a_phantom_peak():
    rows = (
        Attempt(1, 1, 0, 2, 202, 12, 13),
        Attempt(2, 1, 0, 3, 202, 5, 6),
        Attempt(3, 1, 1, 5, 202, 7, 8),
        Attempt(4, 1, 2, 9, 202, 11, 12),
    )
    result = summarize(rows, clients=4, window_us=20)
    assert result.peak_waiting == 2
    assert result.first_peak_us == 3
    assert summarize(rows[::-1], clients=4, window_us=20) == result


def test_errors_and_late_completions_are_different():
    rows = (
        Attempt(1, 1, 0, 10, 202, 20, 50),
        Attempt(2, 1, 1_900_000, 1_950_000, 202, 1_990_000, 2_010_000),
        Attempt(3, 1, 0, 15, 429, -1, -1),
        Attempt(4, 1, 0, 18, 503, -1, -1),
        Attempt(5, 1, 0, 30, 0, -1, -1),
    )
    result = summarize(rows, clients=20, window_us=2_000_000)
    assert (result.attempts, result.accepted, result.completed, result.drained) == (5, 2, 1, 1)
    assert (result.throttled, result.server_errors, result.transport_errors) == (1, 1, 1)
    assert result.completed_rps == 0.5
    assert result.error_rate == 3 / 5
    assert result.server_error_rate == 1 / 4
    assert result.meets_target is False
