from recovery_stats import Observation

from rule_replay.experiments.recovery import FAULTS, report


def test_capture():
    data = report().capture
    assert len(data.rows) == 120
    assert (data.lease_s, data.timeout_ms, data.poll_ms) == (30, 50, 100)


def test_groups():
    for fault in FAULTS:
        rows = [r for r in report().capture.rows if r.fault == fault]
        assert [r.number for r in rows] == list(range(1, 31))
        assert all(isinstance(r, Observation) for r in rows)


def test_timings_and_keys():
    rows = report().capture.rows
    assert all(r.detected_us <= r.ready_us <= r.checked_us for r in rows)
    assert len({r.operation for r in rows}) == len({r.job for r in rows}) == 120
