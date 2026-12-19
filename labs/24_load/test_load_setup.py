from load_stats import Attempt

from rule_replay.experiments.load_capture import recorded


def test_full_capture():
    info = recorded().info
    assert (info.seconds, info.workers, info.delay_ms) == (300, 1, 10)
    assert [s.clients for s in info.stages] == [1, 5, 20, 50, 100]


def test_all_clients_sent_requests():
    data = recorded()
    for stage, rows in zip(data.info.stages, data.groups, strict=True):
        assert {r.client for r in rows} == set(range(1, stage.clients + 1))
        assert all(isinstance(r, Attempt) for r in rows)


def test_ledger_matches_accepted_jobs():
    data = recorded()
    for stage, rows in zip(data.info.stages, data.groups, strict=True):
        assert sum(r.status == 202 for r in rows) == stage.verified > 0
