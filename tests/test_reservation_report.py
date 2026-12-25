"""Reconcile the normalized public projection with every lab 64 observation."""

import sqlite3
from collections import Counter
from dataclasses import replace

import pytest

from rule_replay.experiments import preflight_report, reservation_report, reservation_trial
from rule_replay.experiments.reservation import audit_reservations, reserve
from rule_replay.experiments.reservation_inputs import State

PATH = "/v1/experiments/return-reservation"


@pytest.fixture(scope="module")
def report():
    return reservation_report.report()


def test_read_only_response(client, report):
    response = client.get(PATH)
    assert response.json() == report.model_dump(mode="json")
    assert client.post(PATH).status_code == 405
    assert report.release_evidence is False
    assert all(
        term not in response.text
        for term in ("binding", 'key":', "question", "order_id", "requested", "receipt")
    )
    assert report.runs[0].traces == report.runs[1].traces


@pytest.mark.parametrize(("index", "orders"), [(0, 1), (1, 10)])
def test_all_scenarios_and_attempts(report, index, orders):
    result = report.runs[index]
    schedule = reservation_trial.plan(result.model)
    rows = reservation_trial.run(schedule, reserve)
    assert len(schedule) == result.scenarios == 15 * orders
    assert result.orders == orders
    audit = result.audit
    assert audit.attempts == len(rows) == 19 * orders
    assert audit.decision == "consistent" and audit.release_evidence is False
    assert audit.wrong_status == audit.wrong_state == audit.wrong_writes == audit.violations == 0
    assert Counter(row.actual for row in rows) == {
        "created": orders * 2,
        "replayed": orders * 2,
        "review": orders * 15,
    }
    assert sum(r.writes for r in rows) == audit.created == result.writes == 2 * orders
    assert audit.replayed == 2 * orders and audit.review == 15 * orders
    traces = {t.scenario: t.steps for t in result.traces}
    assert len(traces) == 15
    data = result.model_dump_json()
    for i, row in enumerate(rows):
        assert row.intent.binding not in data and row.intent.key not in data
        assert row.actual == row.expected
        if row.actual == "created":
            assert row.before == State(1, None) and row.after == State(2, row.intent.key)
        else:
            assert row.before == row.after and row.writes == 0
        # Even an otherwise invisible extra UPDATE must stop the audit.
        bad = replace(row, writes=row.writes + 1)
        check = audit_reservations((*rows[:i], bad, *rows[i + 1 :]))
        assert check == replace(audit, wrong_writes=1, violations=1, decision="stop")
    for name, winner, rival in (("a-first", "A", "B"), ("b-first", "B", "A")):
        first, second, last = traces[name]
        assert [s.request for s in traces[name]] == [winner, rival, winner]
        assert [s.actual for s in traces[name]] == ["created", "review", "replayed"]
        assert first.after == second.before == second.after == last.before == last.after
        assert first.after.owner == winner and first.after.revision == 2
    assert traces["missing"][0].before is None
    assert traces["old-key"][0].before.revision == 3
    assert traces["busy"][0].actual == "review"


@pytest.mark.parametrize("source", [preflight_report, reservation_report])
def test_reject_stale_digest(client, monkeypatch, source):
    monkeypatch.setattr(source, "FINGERPRINT", "invalid")
    assert client.get(PATH).status_code == 503


@pytest.mark.parametrize("fault", ["sqlite", "writes", "status", "order", "omission"])
def test_hide_unverifiable_report(client, monkeypatch, fault):
    run = reservation_trial.run

    def corrupted(*args):
        if fault == "sqlite":
            raise sqlite3.OperationalError("private database path")
        a, b, *rest = run(*args)
        if fault == "writes":
            a = replace(a, writes=2)
        if fault == "status":
            b = replace(b, actual="created")
        if fault == "order":
            a, b = b, a
        if fault == "omission":
            rest.pop()
        return a, b, *rest

    monkeypatch.setattr(reservation_trial, "run", corrupted)
    response = client.get(PATH)
    assert response.status_code == 503
    assert response.json() == {"detail": "접수 기록을 검증할 수 없습니다."}
