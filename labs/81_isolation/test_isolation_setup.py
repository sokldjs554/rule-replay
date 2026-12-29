"""Verify that the drill really covers both directions without running the learner function."""

from isolation_demo import collect
from isolation_inputs import PLAN, Probe


def test_real_project_pair():
    rows = collect()
    assert len(rows) == len(set(PLAN)) == 8
    assert tuple(row.case for row in rows) == PLAN
    assert all(isinstance(row, Probe) for row in rows)
    assert all(row.own_read == 200 and row.peer_read == 404 for row in rows)
    assert all(row.mixed_read == 403 and row.peer_write == 404 for row in rows)
    assert all(row.changed is False for row in rows)
