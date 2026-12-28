"""Keep the input fixture runnable independently of the student's submission."""

from triplet_demo import evidence

from rule_replay.audit.causes import TRIPLES
from rule_replay.audit.diagnosis import PLAN, Probe


def test_blinded_input():
    rows = evidence()
    assert all(type(row) is Probe for row in rows)
    assert tuple(row.fixed for row in rows) == PLAN + TRIPLES
    assert len(rows) == 26
    assert all(row.result == "fail" for row in rows[:16])
    assert {p.result for p in rows[16:]} <= {"fail", "pass", "unknown"}
