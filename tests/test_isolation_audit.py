"""The sandbox report must exercise real routes without touching the operator's workspace."""

import json
import os
from dataclasses import replace
from secrets import token_hex

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from rule_replay import db, store
from rule_replay.api import create_app

URL = "/v1/audits/isolation"


def snapshot(engine):
    with engine.connect() as conn:
        return [
            conn.execute(select(t).order_by(*t.primary_key.columns)).all()
            for t in db.metadata.sorted_tables
        ]


def test_real_matrix_is_bounded_and_repeatable(client, engine):
    before = snapshot(engine)
    res = client.post(URL)
    assert res.status_code == 200
    report = res.json()
    assert set(report) == {"version", "release_evidence", "assessment", "rows"}
    assert report["version"] == "project-isolation-v1"
    assert report["release_evidence"] is False
    assert report["assessment"] == {"status": "isolated", "exposed": [], "gaps": []}
    assert report["rows"] == [
        dict(
            case=[source, peer, kind],
            own_read=200,
            peer_read=404,
            mixed_read=403,
            peer_write=404,
            changed=False,
        )
        for source, peer in (("alpha", "beta"), ("beta", "alpha"))
        for kind in ("prompt", "review", "release", "experiment")
    ]
    assert snapshot(engine) == before


def test_operator_settings_and_database_are_not_used_for_drill(engine, monkeypatch):
    owner, reader = token_hex(24), token_hex(24)
    config = json.dumps({"alpha": {"owner": owner, "read": reader}})
    monkeypatch.setenv("RR_PROJECT_KEYS", config)
    monkeypatch.setenv("RR_REGISTRY_RPM", "1")
    with store.project("alpha"), engine.begin() as conn:
        store.seed(conn)
    before = snapshot(engine)
    with TestClient(create_app(engine)) as client:

        def headers(key):
            return {"Authorization": "Bearer " + key, "X-Project": "alpha"}

        assert client.post(URL).status_code == 403
        assert client.post(URL, headers=headers(reader)).status_code == 403
        result = client.post(URL, headers=headers(owner))
        assert result.status_code == 200 and result.json()["assessment"]["status"] == "isolated"
        assert owner not in result.text and reader not in result.text
        assert result.headers["X-Project"] == "alpha"
        assert client.get("/v1/registry", headers=headers(reader)).status_code == 200
        assert client.get("/v1/registry", headers=headers(reader)).status_code == 429
    assert os.environ["RR_PROJECT_KEYS"] == config
    assert snapshot(engine) == before


@pytest.mark.parametrize(("change", "expected"), [(True, "exposed"), (None, "inconclusive")])
def test_api_and_policy_gate_use_the_same_verdict(client, monkeypatch, change, expected):
    from rule_replay import pr_check
    from rule_replay.audit import isolation_trial as trial
    from rule_replay.audit.isolation_inputs import PLAN, Probe

    rows = tuple(Probe(key, 200, 404, 403, 404, False) for key in PLAN)
    altered = (replace(rows[0], changed=change), *rows[1:])
    monkeypatch.setattr(trial, "collect", lambda: altered)
    report = client.post(URL).json()
    assert report["assessment"]["status"] == expected
    assert report["assessment"]["exposed" if change else "gaps"] == [list(PLAN[0])]
    assert report["release_evidence"] is False
    assert pr_check.isolation_check()[-1] is False


def test_probe_detects_a_committed_change_despite_a_404(monkeypatch):
    from rule_replay import api
    from rule_replay.audit import isolation_trial

    original = api.create_app

    def simulated_app(engine, **kwargs):
        app = original(engine, **kwargs)

        @app.middleware("http")
        async def simulate_bad_denial(request, call_next):
            response = await call_next(request)
            if (
                request.method == "PUT"
                and request.headers.get("X-Project") == "beta"
                and response.status_code == 404
            ):
                # Only perturb this disposable fixture. Keep the number of rows identical.
                table = db.registry_objects
                with engine.begin() as conn:
                    conn.execute(
                        table.update().where(table.c.project_id == "alpha").values(created_ns=0)
                    )
            return response

        return app

    monkeypatch.setattr(api, "create_app", simulated_app)
    report = isolation_trial.run()
    assert report.rows[0].peer_write == 404 and report.rows[0].changed
    assert report.assessment.exposed == (("alpha", "beta", "prompt"),)
    assert report.assessment.status == "exposed"


def test_overlapping_drill_does_not_mix_results_or_leave_lock_held(client, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier, Event

    from rule_replay.audit import isolation_trial

    started, release = Barrier(3, timeout=10), Event()

    def wait_then_fail():
        if not release.is_set():
            started.wait()
            assert release.wait(10)
        raise ValueError("setup")

    monkeypatch.setattr(isolation_trial, "run", wait_then_fail)
    with ThreadPoolExecutor(2) as pool:
        first, second = (pool.submit(client.post, URL) for _ in range(2))
        try:
            started.wait()
            assert client.post(URL).status_code == 429
        finally:
            release.set()
        assert first.result().status_code == second.result().status_code == 503
    assert client.post(URL).status_code == 503
