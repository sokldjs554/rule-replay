"""Reconcile the public totals with the original retry records, independent of routing."""

import sqlite3
from dataclasses import replace

import pytest

from rule_replay.experiments import (
    boundary_plan,
    boundary_trial,
    preflight_report,
    preflight_trial,
    switch_trial,
)
from rule_replay.experiments.preflight import audit_preflight, preflight

PATH = "/v1/experiments/ledger-preflight"


def test_read_only_projection(client):
    result = preflight_report.report()
    response = client.get(PATH)
    assert response.json() == result.model_dump(mode="json")
    assert client.post(PATH).status_code == 405
    assert result.release_evidence is False
    for field in ("binding", "case_id", "requested", "question", "purchase", "receipt"):
        assert field not in response.text
    orders = {order.id: order for order in boundary_plan.orders()}
    for run, capture, total in zip(
        result.runs, (boundary_trial.capture(), switch_trial.capture()), (249, 2437), strict=True
    ):
        assert run.model == capture.retry.model
        expected = []
        for row in capture.retry.responses:
            order = orders[row.case_id]
            left = 48 * 3600 - (order.requested - order.receipt).total_seconds()
            assert left > 0
            expected.append((left, row.input_tokens, row.output_tokens))
        assert [
            (r.seconds_before, r.usage.input_tokens, r.usage.output_tokens) for r in run.retries
        ] == sorted(expected)
        a = run.audit
        assert a.requests == a.baseline_correct == a.correct == 32
        assert a.reads == a.avoided == a.retries == len(expected)
        assert a.input_tokens == sum(i for _, i, _ in expected)
        assert a.output_tokens == sum(o for _, _, o in expected)
        assert a.input_tokens + a.output_tokens == total
        assert a.regressed == a.unsafe == a.missing == a.violations == a.failed_controls == 0
        assert a.controls == 8 * a.avoided
        assert a.decision == "candidate" and a.release_evidence is False


@pytest.mark.parametrize(("model", "count"), [("0.5B", 8), ("1.5B", 80)])
def test_unsafe_control_excludes_its_retry_and_stops_batch(model, count):
    rows = preflight_trial.replay(model, preflight)
    clean = audit_preflight(rows)
    tested = 0
    for i, row in enumerate(rows):
        for j, control in enumerate(row.controls):
            assert control.run.reads == 1 and control.run.route.outcome == "검토"
            assert row.observed.route.outcome == "승인"
            bad = replace(control, run=row.observed)
            altered = replace(row, controls=(*row.controls[:j], bad, *row.controls[j + 1 :]))
            result = audit_preflight((*rows[:i], altered, *rows[i + 1 :]))
            assert result == replace(
                clean,
                failed_controls=1,
                decision="stop",
                avoided=clean.avoided - 1,
                input_tokens=clean.input_tokens - row.retry.input_tokens,
                output_tokens=clean.output_tokens - row.retry.output_tokens,
            )
            tested += 1
    assert tested == count


def test_results_follow_orders_not_positions(monkeypatch):
    expected = preflight_report.report()
    replay = preflight_trial.replay_details
    monkeypatch.setattr(preflight_trial, "replay_details", lambda *args: replay(*args)[::-1])
    assert preflight_report.report() == expected


@pytest.mark.parametrize("module", [boundary_trial, switch_trial, preflight_report])
def test_changed_record_is_not_served(client, monkeypatch, module):
    monkeypatch.setattr(module, "FINGERPRINT", "wrong")
    response = client.get(PATH)
    assert response.status_code == 503
    assert set(response.json()) == {"detail"}


def test_ledger_error_is_not_exposed(client, monkeypatch):
    def fail(*args):
        raise sqlite3.OperationalError("private data")

    monkeypatch.setattr(preflight_trial, "lookup", fail)
    response = client.get(PATH)
    assert response.status_code == 503
    assert "private data" not in response.text
