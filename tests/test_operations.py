"""The operations view is a bounded, project-scoped read model."""

import json

from fastapi.testclient import TestClient
from test_project_isolation import EXPERIMENT, headers, keyring

from rule_replay import operations as ops
from rule_replay import store
from rule_replay.api import create_app

URL = "/v1/operations"


def test_window_boundaries_percentile_and_capacity():
    meter = ops.Meter()
    assert meter.summary("a", 0).p95_ms is None
    for i in range(1, 21):
        meter.add(
            "a",
            ops.Hit(
                id=str(i), route="GET /v1/workspace", status=503 if i == 2 else 200, ms=i, at_ms=i
            ),
            i,
        )
    sample = meter.summary("a", ops.WINDOW + 1)
    assert (sample.requests, sample.p95_ms, sample.server_errors) == (20, 19, 1)
    assert sum(bucket.count for bucket in sample.buckets) == 20
    assert sum(bucket.errors for bucket in sample.buckets) == 1
    assert meter.summary("a", ops.WINDOW + 21).requests == 0
    for i in range(ops.CAP + 1):
        meter.add(
            "b", ops.Hit(id=str(i), route="GET /v1/workspace", status=200, ms=i, at_ms=i), i / 1000
        )
    full = meter.summary("b", 1)
    assert full.requests == ops.CAP and full.truncated
    assert full.recent[0].id == str(ops.CAP)
    assert not meter.summary("b", ops.WINDOW + 1).truncated


def test_safe_route_template_and_dashboard_does_not_count_itself(client):
    assert client.get(URL).json()["http"]["requests"] == 0
    error = client.get("/v1/releases/private-order-123?key=private-query")
    assert error.status_code == 404
    client.get("/v1/alerts")
    response = client.get(URL)
    assert response.headers["cache-control"] == "no-store"
    assert "private-" not in response.text
    data = response.json()
    assert data["http"]["requests"] == 1
    assert data["http"]["client_errors"] == 1
    assert data["http"]["recent"][0]["route"] == "GET /v1/releases/{key}"
    assert data["http"]["recent"][0]["id"] == error.headers["x-request-id"]
    assert data["release_evidence"] is False
    assert data["held_microusd"] == 0
    assert client.get(URL).json()["http"]["requests"] == 1


def test_project_scopes_queue_budget_and_requests(engine):
    keys = keyring("alpha", "beta")
    for project in keys:
        with store.project(project), engine.begin() as conn:
            store.seed(conn)
    app = create_app(
        engine, settings={"RR_PROJECT_KEYS": json.dumps(keys), "RR_WORKER_MODE": "external"}
    )
    with TestClient(app) as c:
        a, b = headers(keys), headers(keys, "beta")
        assert c.get(URL).status_code == 403
        response = c.post(
            "/v1/experiments", headers=a | {"Idempotency-Key": "hidden-key"}, json=EXPERIMENT
        )
        assert response.status_code == 202
        c.post("/v1/releases", json={"case_id": "R10", "fault": "reject"}, headers=a)
        first = c.get(URL, headers=headers(keys, "alpha", "read"))
        assert first.json()["queue"] == {"queued": 1}
        assert first.json()["alerts"] == {"local": 1}
        assert first.json()["held_microusd"] == EXPERIMENT["cap_microusd"]
        assert "hidden-key" not in first.text and a["Authorization"].split()[1] not in first.text
        second = c.get(URL, headers=b).json()
        assert second["http"]["requests"] == 0
        assert second["queue"] == second["alerts"] == {}
        assert second["held_microusd"] == 0
        c.post(response.json()["status_url"] + "/cancel", headers=a)
        assert c.get(URL, headers=a).json()["held_microusd"] == 0


def test_legacy_access_requires_credential(engine):
    with TestClient(create_app(engine, settings={"RR_READ_TOKEN": "private"})) as c:
        assert c.get(URL).status_code == 403
        assert c.get(URL, headers={"Authorization": "Bearer private"}).status_code == 200


def test_backend_error_visible_without_exception_content(engine):
    app = create_app(engine)

    @app.get("/v1/check-failure")
    def broken():
        raise RuntimeError("private detail")

    with TestClient(app, raise_server_exceptions=False) as c:
        assert c.get("/v1/check-failure").status_code == 500
        data = c.get(URL)
        assert data.json()["http"]["server_errors"] == 1
        assert "private detail" not in data.text


def test_trace_coverage_and_error_are_counted_separately(client):
    from test_registry import setup

    item = setup(client)
    for i, spans in enumerate(
        ([], [dict(operation="tool", arm="after", duration_ns=180, status="error")])
    ):
        res = client.post(
            "/v1/traces", headers={"Idempotency-Key": f"case-{i}"}, json=item | {"spans": spans}
        )
        assert res.status_code == 201
    assert client.get(URL).json()["traces"] == dict(sampled=2, without_spans=1, with_error=1)
