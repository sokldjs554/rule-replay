"""Audit conformance and privacy of the frozen recovery projection."""

from dataclasses import replace

import pytest

from rule_replay.experiments import preflight_report, reconcile_report, reconcile_trial
from rule_replay.experiments.reconcile import recover
from rule_replay.experiments.reconcile_inputs import Decision
from rule_replay.experiments.reservation_inputs import State

PATH = "/v1/experiments/return-reconcile"


@pytest.fixture(scope="module")
def report():
    return reconcile_report.report()


def test_public_read_only_report(client, report):
    response = client.get(PATH)
    assert response.json() == report.model_dump(mode="json")
    assert client.post(PATH).status_code == 405
    assert report.release_evidence is False
    assert report.runs[0].traces == report.runs[1].traces
    for field in ('"binding"', '"owner"', '"key"', '"receipt"', '"question"', '"order_id"'):
        assert field not in response.text


@pytest.mark.parametrize(("index", "n"), [(0, 1), (1, 10)])
def test_reconcile_against_observed_queries(index, n, report):
    run = report.runs[index]
    batch = reconcile_trial.requests(run.model)
    assert len(batch) == run.orders == n
    assert run.attempts == run.confirmed + run.review == 14 * n
    assert run.retries == 6 * n and run.writes == 3 * n
    assert run.confirmed == 4 * n and run.saved_in_review == 2 * n
    data = report.model_dump_json()
    for order in batch:
        assert order.key not in data and order.binding not in data
        rows = reconcile_trial.replay((order,), reconcile_trial.Script(), recover)
        assert len(rows) == len(run.traces) == 14
        assert sum(len(r.reads) for r in rows) == 19
        assert sum(r.reply is not None for r in rows) == 6
        assert sum(r.writes for r in rows) == 3
        for row, public in zip(rows, run.traces, strict=True):
            assert not row.errors and row.scenario == public.scenario
            assert row.result == public.decision
            assert row.reply == public.reply and row.writes == public.writes
            if row.result.action == "confirm":
                assert row.reads[-1] == row.final == State(order.revision + 1, order.key)
            if row.result.action == "review" and row.final == State(order.revision + 1, order.key):
                assert row.reads[-1] == "timeout"


def test_response_and_saved_state_can_disagree(report):
    cases = {r.scenario: r for r in report.runs[1].traces}
    saved = cases["lost-commit"]
    undone = cases["lost-rollback"]
    assert saved.reply == undone.reply == "timeout"
    assert saved.decision == Decision("confirm", "matched") and saved.final == "mine"
    assert undone.decision == Decision("review", "exhausted") and undone.final == "empty"
    rival = cases["rival-during"]
    missed = cases["verify-timeout"]
    assert rival.reply == missed.reply == "returned"
    assert rival.reads == ("empty", "rival") and rival.writes == 0
    assert missed.reads == ("empty", "timeout") and missed.writes == 1
    assert missed.final == "mine" and missed.decision.action == "review"
    assert cases["in-flight"].reads == ("locked",)
    assert cases["unverified"].reads == ()


@pytest.mark.parametrize("source", [preflight_report, reconcile_report])
def test_digest_mismatch_disables_endpoint(client, monkeypatch, source):
    monkeypatch.setattr(source, "FINGERPRINT", "changed")
    assert client.get(PATH).status_code == 503


@pytest.mark.parametrize(
    "fault", ["decision", "writes", "reads", "reply", "final", "order", "missing", "error"]
)
def test_changed_observations_never_reach_client(client, monkeypatch, fault):
    replay = reconcile_trial.replay

    def changed(*args):
        rows = list(replay(*args))
        saved = rows[2]
        patches = {
            "decision": {"result": Decision("review", "timeout")},
            "writes": {"writes": 0},
            "reads": {"reads": ("timeout",)},
            "reply": {"reply": "returned"},
            "final": {"final": None},
            "error": {"errors": ("state",)},
        }
        if fault == "missing":
            rows.pop()
        elif fault == "order":
            rows.reverse()
        else:
            rows[2] = replace(saved, **patches[fault])
        return tuple(rows)

    monkeypatch.setattr(reconcile_trial, "replay", changed)
    response = client.get(PATH)
    assert response.status_code == 503
    assert response.json() == {"detail": "접수 복구 기록을 검증할 수 없습니다."}
