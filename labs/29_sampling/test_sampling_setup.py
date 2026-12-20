import pytest
from sampling_demo import hypothetical, replay_rows

from rule_replay.experiments.inference_stats import zero_event_bound


@pytest.mark.parametrize(
    ("fault", "outcome"), [("none", "clear"), ("unavailable", "unknown"), ("missing", "violation")]
)
def test_release_inputs(fault, outcome):
    rows = replay_rows(fault)
    assert len(rows) == len({r.id for r in rows}) == len({r.family for r in rows}) == 11
    assert all(r.source == "development" for r in rows)
    assert {r.id: r.outcome for r in rows} == {
        r.id: outcome if r.id == "R10" else "clear" for r in rows
    }


def test_hypothetical_inputs_are_separate():
    rows = hypothetical(299)
    assert len({r.family for r in rows}) == 299
    assert all(r.source == "independent" and r.outcome == "clear" for r in rows)
    assert zero_event_bound(298).below_one_percent is False
    assert zero_event_bound(299).below_one_percent is True
