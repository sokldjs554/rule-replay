from tail_latency import Sample

from rule_replay.experiments.api_timing import recorded


def test_protocol():
    info = recorded().info
    assert (info.rounds, info.count, info.warmup_seconds) == (3, 10_000, 60)
    assert len(info.warmup_cycles) == 3


def test_complete_rounds():
    rows = recorded().samples
    assert len(rows) == 30_000
    assert all(isinstance(row, Sample) for row in rows)
    assert {(r.round, r.sequence) for r in rows} == {
        (i, j) for i in range(1, 4) for j in range(1, 10_001)
    }


def test_completion_includes_both_requests():
    assert all(r.completion_us >= r.submit_us + r.status_us for r in recorded().samples)
