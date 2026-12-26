"""The public view must preserve the distinction between a ticket and a resolution."""

from dataclasses import replace

import pytest

from rule_replay.experiments import handoff_report, handoff_trial, reconcile_trial, triage_report
from rule_replay.experiments.handoff import audit_resolution, submit_handoff
from rule_replay.experiments.handoff_inputs import Resolution
from rule_replay.experiments.reconcile_trial import Script

PATH = "/v1/experiments/return-handoff"


@pytest.fixture(scope="module")
def report():
    return handoff_report.report()


def test_projection(client, report):
    response = client.get(PATH)
    assert response.status_code == 200
    assert response.json() == report.model_dump(mode="json")
    assert client.post(PATH).status_code == 405
    assert report.release_evidence is False
    for field in (
        "binding",
        "incident",
        "evidence",
        "ticket",
        "owner",
        "key",
        "order_id",
        "question",
    ):
        assert f'"{field}"' not in response.text
    for run in report.runs:
        for item in reconcile_trial.requests(run.model):
            assert item.binding not in response.text and item.key not in response.text


@pytest.mark.parametrize(("index", "n"), [(0, 1), (1, 10)])
def test_representative_paths_match_every_observation(report, index, n):
    source = triage_report.report().runs[index]
    r = report.runs[index]
    assert r.orders == source.orders == n and r.model == source.model
    assert r.puts == 21 * n
    assert r.created == r.duplicates == r.conflicts == r.tickets == source.base.handoffs == 7 * n
    b, c = r.base, r.controls
    assert b.cases == b.pending == r.tickets
    assert b.reads == b.resolved == b.disputed == b.false_resolutions == 0
    assert c.cases == 17 * n and c.reads == 13 * n
    assert (c.resolved, c.pending, c.disputed, c.false_resolutions) == (n, 3 * n, 13 * n, 0)
    assert len(b.traces) == 7 and len(c.traces) == 17
    batch = handoff_trial.run_source(source, Script(), submit_handoff, audit_resolution)
    for base, group in [(True, b), (False, c)]:
        rows = [row for row in batch.rows if (row.condition == "base") == base]
        for row, path in zip(rows, group.traces * n, strict=True):
            assert not row.errors
            assert (row.scenario, row.condition) == (path.scenario, path.condition)
            assert (row.reads, row.saved, row.result) == (path.reads, path.saved, path.result)


def test_saved_does_not_imply_resolved(report):
    for run in report.runs:
        paths = {t.condition: t for t in run.controls.traces if t.saved}
        assert {k for k, t in paths.items() if t.result.status == "disputed"} == {
            "wrong-ticket",
            "stale",
            "replica",
            "swapped",
        }
        assert {k for k, t in paths.items() if t.result.status == "pending"} == {
            "hold",
            "timeout",
            "locked",
        }
        assert paths["stored"].result == Resolution("resolved", "matched")
        reported = [t for t in run.controls.traces if t.condition == "reported"]
        assert len(reported) == 7
        assert all(not t.saved and t.result.status == "disputed" for t in reported)


@pytest.fixture(scope="module")
def original():
    source = triage_report.report().runs[0]
    return source, handoff_trial.run_source(source, Script(), submit_handoff, audit_resolution)


@pytest.mark.parametrize(
    "fault",
    ["puts", "tickets", "deliveries", "missing", "order", "saved", "reads", "result", "errors"],
)
def test_reject_corruption_with_or_without_changed_totals(monkeypatch, original, fault):
    source, batch = original
    rows = batch.rows
    if fault in ("puts", "tickets"):
        batch = replace(batch, **{fault: getattr(batch, fault) + 1})
    elif fault == "deliveries":
        batch = replace(batch, deliveries=batch.deliveries[::-1])
    elif fault == "missing":
        batch = replace(batch, rows=rows[:-1])
    elif fault == "order":
        batch = replace(batch, rows=(rows[1], rows[0], *rows[2:]))
    else:
        value = {
            "saved": True,
            "reads": 1,
            "result": Resolution("resolved", "matched"),
            "errors": ("result",),
        }
        batch = replace(batch, rows=(replace(rows[0], **{fault: value[fault]}), *rows[1:]))
    monkeypatch.setattr(handoff_trial, "run_source", lambda *_: batch)
    with pytest.raises(ValueError):
        handoff_report.measure(source, Script())


@pytest.mark.parametrize("module", [handoff_report, triage_report])
def test_stale_reports_are_unavailable(client, monkeypatch, module):
    monkeypatch.setattr(module, "FINGERPRINT", "stale")
    assert client.get(PATH).status_code == 503
