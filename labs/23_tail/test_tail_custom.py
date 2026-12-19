from dataclasses import replace

from tail_latency import Latency, Sample, summarize


def test_nearest_rank_without_interpolation():
    times = (10, 20, 100, 900)
    rows = tuple(Sample(1, i, t, 5, t + 10) for i, t in enumerate(times, start=1))
    result = summarize(rows, rounds=1, per_round=4)
    assert result[0].submit == Latency(20, 900, 900)


def test_pooling_can_hide_a_slow_round():
    # 50건 중 한 건이 느리면 p99는 최댓값이지만 100건에서는 두 번째로 큰 값이다.
    fast = tuple(Sample(1, i, 100_000, 0, 100_000) for i in range(1, 51))
    slow = tuple(replace(row, round=2) for row in fast[:-1]) + (
        Sample(2, 50, 800_001, 0, 800_001),
    )
    rows = fast + slow
    first, second = summarize(rows, rounds=2, per_round=50)
    assert first.meets_target is True
    assert second.meets_target is False
    assert second.submit == Latency(100_000, 100_000, 800_001)

    pooled = tuple(replace(row, round=1, sequence=i) for i, row in enumerate(rows, start=1))
    combined = summarize(pooled, rounds=1, per_round=100)[0]
    assert combined.submit.p99_us == 100_000
    assert combined.meets_target is True
