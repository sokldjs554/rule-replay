from rollout_stats import ROUNDS, SCENARIOS, Observation

from rule_replay.experiments.rollout import report


def test_sandbox_only():
    data = report()
    assert data.release_evidence is False
    assert data.capture.synthetic_review and data.capture.accelerated_clock


def test_trials():
    rows = report().capture.rows
    assert len(rows) == 100
    for scenario in SCENARIOS:
        assert [r.number for r in rows if r.scenario == scenario] == list(range(1, ROUNDS + 1))


def test_probe_order():
    for trial in report().capture.rows:
        sample = trial.observation()
        assert isinstance(sample, Observation)
        assert [r.served for r in sample.routes] == [s.served for s in trial.steps[2:]]
