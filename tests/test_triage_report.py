"""Trace integrity, privacy, and separation of real baseline counts from controls."""

from dataclasses import replace

import pytest

from rule_replay.experiments import deferred_report, triage_report, triage_trial
from rule_replay.experiments.reconcile_trial import Script
from rule_replay.experiments.triage import recover_once
from rule_replay.experiments.triage_inputs import Outcome

PATH = "/v1/experiments/return-triage"


@pytest.fixture(scope="module")
def report():
    return triage_report.report()


def test_public_projection(client, report):
    response = client.get(PATH)
    assert response.status_code == 200
    assert response.json() == report.model_dump(mode="json")
    assert client.post(PATH).status_code == 405
    assert report.release_evidence is False
    for field in ("binding", "key", "owner", "order_id", "question", "receipt"):
        assert f'"{field}"' not in response.text
    for source in deferred_report.report().runs:
        for item in triage_trial.source_requests(source):
            assert item.binding not in response.text and item.key not in response.text


@pytest.mark.parametrize(("idx", "n"), [(0, 1), (1, 10)])
def test_every_trace_and_denominator(report, idx, n):
    source = deferred_report.report().runs[idx]
    run = report.runs[idx]
    assert run.model == source.model and run.orders == source.orders == n
    base, controls = run.base, run.controls
    assert run.attempts == run.confirmed + base.handoffs == 14 * n
    assert run.before == source.confirmed == 6 * n
    assert base.cases == source.review == 8 * n
    assert base.claims == base.reads == base.writes == base.confirmations == n
    assert base.saved_in_handoff == base.false_confirmations == 0
    assert controls.cases == controls.claims == 12 * n and controls.reads == 11 * n
    assert controls.confirmations == 2 * n and controls.handoffs == 10 * n
    assert controls.writes == 5 * n and controls.saved_in_handoff == 4 * n
    assert controls.false_confirmations == 0
    assert len(base.traces) == 8 and len(controls.traces) == 12
    for item in triage_trial.source_requests(source):
        rows = triage_trial.run((item,), Script(), recover_once)
        for is_base, group in [(True, base), (False, controls)]:
            part = [r for r in rows if (r.condition == "base") == is_base]
            for r, path in zip(part, group.traces, strict=True):
                assert not r.errors
                assert path.name == (r.scenario if is_base else r.condition)
                assert path.calls == r.calls and path.result == r.result
                assert path.saved == r.saved and path.writes == r.writes
                assert path.reply == r.reply and path.retries == r.retries


def test_control_disagreements_are_preserved(report):
    small, large = report.runs
    assert small.controls.traces == large.controls.traces
    assert small.base.traces == large.base.traces
    traces = {t.name: t for t in small.controls.traces}
    commit, rollback = traces["lost-commit"], traces["lost-rollback"]
    assert commit.reply == rollback.reply == "timeout"
    assert commit.saved and commit.result.action == "confirm"
    assert not rollback.saved and rollback.result == Outcome("handoff", "empty")
    assert traces["same"].writes == 0 and traces["same"].saved
    assert traces["held"].calls == ("claim",)
    assert {t.name for t in traces.values() if t.saved and t.result.action == "handoff"} == {
        "read-timeout",
        "read-locked",
        "replica",
        "swapped",
    }


@pytest.mark.parametrize("source", [deferred_report, triage_report])
def test_invalid_fingerprint(client, monkeypatch, source):
    monkeypatch.setattr(source, "FINGERPRINT", "invalid")
    assert client.get(PATH).status_code == 503


@pytest.mark.parametrize(
    "fault",
    [
        "missing",
        "duplicate",
        "calls",
        "reply",
        "saved",
        "writes",
        "prior",
        "retries",
        "outcome",
        "errors",
    ],
)
def test_withhold_changed_records(client, monkeypatch, fault):
    run = triage_trial.run

    def altered(*args):
        rows = list(run(*args))
        idx = next(i for i, r in enumerate(rows) if r.condition == "lost-commit")
        patches = {
            "calls": {"calls": ("claim",)},
            "reply": {"reply": True},
            "saved": {"saved": False},
            "writes": {"writes": 0},
            "prior": {"prior_reason": "missing"},
            "retries": {"retries": 1},
            "outcome": {"result": Outcome("handoff", "timeout")},
            "errors": {"errors": ("state",)},
        }
        if fault == "missing":
            rows.pop()
        elif fault == "duplicate":
            rows[idx] = rows[idx + 1]
        else:
            rows[idx] = replace(rows[idx], **patches[fault])
        return tuple(rows)

    monkeypatch.setattr(triage_trial, "run", altered)
    response = client.get(PATH)
    assert response.status_code == 503
    assert response.json() == {"detail": "접수 이관 기록을 검증할 수 없습니다."}
