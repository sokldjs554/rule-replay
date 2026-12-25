"""Check the public follow-up against both prior outcomes and unaggregated observations."""

from collections import Counter
from dataclasses import replace

import pytest

from rule_replay.experiments import deferred_report, deferred_trial, reconcile_report
from rule_replay.experiments.deferred import verify_later
from rule_replay.experiments.deferred_inputs import Result
from rule_replay.experiments.reconcile_trial import Script

PATH = "/v1/experiments/return-deferred"


@pytest.fixture(scope="module")
def report():
    return deferred_report.report()


def test_public_read_only_projection(client, report):
    response = client.get(PATH)
    assert response.json() == report.model_dump(mode="json")
    assert client.post(PATH).status_code == 405
    assert report.release_evidence is False
    assert report.runs[0].checks == report.runs[1].checks
    for field in ("binding", "owner", "key", "order_id", "question", "receipt"):
        assert f'"{field}"' not in response.text
    for run in report.runs:
        for item in deferred_trial.requests(run.model):
            assert item.key not in response.text and item.binding not in response.text


@pytest.mark.parametrize(("index", "n"), [(0, 1), (1, 10)])
def test_evidence_by_order_and_timeout_path(report, index, n):
    run = report.runs[index]
    source = reconcile_report.report().runs[index]
    assert run.orders == source.orders == n
    assert run.attempts == source.attempts == run.confirmed + run.review == 14 * n
    assert run.before == source.confirmed == 4 * n
    assert run.recovered == run.reads == source.saved_in_review == 2 * n
    assert run.confirmed == 6 * n and run.review == 8 * n
    assert run.controls == 24 * n and run.control_reads == 20 * n
    assert run.control_confirms == 0
    checks = {x.condition: x for x in run.checks}
    assert len(checks) == 13
    assert checks["late"].observed_ms == 5001
    assert checks["stale"].observed_ms == 999
    assert checks["replica"].result == Result("review", "not_primary")
    assert checks["early"].result == Result("wait", "too_early", 1)
    for item in deferred_trial.requests(run.model):
        rows = deferred_trial.run((item,), Script(), verify_later)
        followups = [r for r in rows if r.previous.reason == "timeout"]
        assert Counter(r.condition for r in followups) == {name: 2 for name in checks}
        for row in rows:
            if row.previous.reason != "timeout":
                assert row.result == Result("keep", "unchanged") and row.reads == 0
            else:
                check = checks[row.condition]
                assert row.result == check.result and row.reads == check.reads
                assert row.observed_ms == check.observed_ms
                assert (row.result.action == "confirm") == (row.condition == "base")


@pytest.mark.parametrize("source", [deferred_report, reconcile_report])
def test_stale_reports_are_not_served(client, monkeypatch, source):
    monkeypatch.setattr(source, "FINGERPRINT", "stale")
    assert client.get(PATH).status_code == 503


@pytest.mark.parametrize(
    "fault", ["missing", "trace", "reads", "source", "late", "error", "prior"]
)
def test_invalid_followup_is_withheld(client, monkeypatch, fault):
    run = deferred_trial.run

    def changed(*args):
        rows = list(run(*args))
        i = next(i for i, r in enumerate(rows) if r.condition == "late")
        patches = {
            "trace": {"scenario": "verify-timeout"},
            "reads": {"reads": 2},
            "source": {"condition": "base"},
            "late": {"observed_ms": 5000},
            "error": {"errors": ("changed",)},
            "prior": {"previous": rows[0].previous},
        }
        if fault == "missing":
            rows.pop()
        else:
            rows[i] = replace(rows[i], **patches[fault])
        return tuple(rows)

    monkeypatch.setattr(deferred_trial, "run", changed)
    response = client.get(PATH)
    assert response.status_code == 503
    assert response.json() == {"detail": "접수 재확인 기록을 검증할 수 없습니다."}
