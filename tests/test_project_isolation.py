"""Exercise the same app, pool and logical IDs under two different principals."""

import json
import os
from concurrent.futures import ThreadPoolExecutor
from secrets import token_hex
from threading import Barrier
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from rule_replay import db, store
from rule_replay.api import create_app
from rule_replay.experiments.report import recorded_report
from rule_replay.registry import jobs, queue

WORKSPACE = "/v1/workspace"
ARTIFACTS = "/v1/artifacts"
REPLAYS = "/v1/state-replays"
TEMPLATE = {"template": "{policy}\n문의 {question}\n기한 {limit}"}
EXPERIMENT = {
    "mode": "recorded",
    "pair": "BE",
    "capture": recorded_report().capture.digest,
    "cap_microusd": 396000,
}


def keyring(*names):
    return {p: {r: token_hex(24) for r in ("read", "evaluate", "approve", "owner")} for p in names}


def headers(keys, project="alpha", role="owner"):
    return {"X-Project": project, "Authorization": "Bearer " + keys[project][role]}


def test_legacy_never_accepts_another_project(client):
    for path in (WORKSPACE, "/v1/registry", "/v1/experiments/runs"):
        assert client.get(path, headers={"X-Project": "other"}).status_code == 403
    assert client.get(WORKSPACE).status_code == 200


@pytest.mark.parametrize(
    "raw",
    [
        "",
        "null",
        "{}",
        '{"a":{}}',
        '{"a":{"read":"short"}}',
        '{"a":{},"a":{}}',
        '{"a":{"admin":"bad"}}',
    ],
)
def test_malformed_config_never_disables_auth(raw, engine, monkeypatch):
    monkeypatch.setenv("RR_PROJECT_KEYS", raw)
    with pytest.raises(ValueError, match="RR_PROJECT_KEYS"):
        create_app(engine)


def test_reused_secret_is_rejected_without_echo(engine, monkeypatch):
    keys = keyring("alpha", "beta")
    keys["beta"]["read"] = keys["alpha"]["owner"]
    monkeypatch.setenv("RR_PROJECT_KEYS", json.dumps(keys))
    with pytest.raises(ValueError) as err:
        create_app(engine)
    assert keys["alpha"]["owner"] not in str(err.value)


@pytest.fixture
def pair(engine, monkeypatch):
    keys = keyring("alpha", "beta")
    monkeypatch.setenv("RR_PROJECT_KEYS", json.dumps(keys))
    with engine.begin() as conn:
        for name in keys:
            with store.project(name):
                assert store.seed(conn) == "created"
                assert store.seed(conn) == "unchanged"
    with TestClient(create_app(engine)) as client:
        yield client, keys


def test_no_fallback_or_duplicate_selector(pair):
    client, keys = pair
    valid = headers(keys)
    for bad in [
        {},
        {"X-Project": "alpha"},
        {"Authorization": valid["Authorization"]},
        valid | {"X-Project": "beta"},
        valid | {"X-Project": "commerce"},
        [*valid.items(), ("X-Project", "alpha")],
        [*valid.items(), ("Authorization", valid["Authorization"])],
    ]:
        for path in (WORKSPACE, "/v1/experiments/runs", "/v1/registry"):
            res = client.get(path, headers=bad)
            assert res.status_code == 403 and "alpha" not in res.text
        assert client.post("/v1/reviews", headers=bad).status_code == 403
    res = client.get(WORKSPACE, headers=valid)
    assert res.status_code == 200 and res.headers["X-Project"] == "alpha"
    assert res.headers["Cache-Control"] == "no-store"
    assert keys["alpha"]["owner"] not in res.text
    assert client.get("/healthz").status_code == 200


def test_project_roles(pair):
    client, keys = pair
    read = headers(keys, role="read")
    writer = headers(keys, role="evaluate")
    approver = headers(keys, role="approve")
    assert client.get(WORKSPACE, headers=read).status_code == 200
    for path in (ARTIFACTS, REPLAYS, "/v1/reviews", "/v1/releases", "/v1/audits/returns"):
        assert client.post(path, json={}, headers=read).status_code == 403
    assert client.post(ARTIFACTS, json=TEMPLATE, headers=writer).status_code == 201
    assert client.post(ARTIFACTS, json=TEMPLATE, headers=approver).status_code == 403
    assert client.post("/v1/releases/other/approve", headers=writer).status_code == 403
    assert client.post("/v1/reviews", headers=approver).status_code == 201


def test_resources_are_private_even_with_valid_credentials(pair, engine):
    client, keys = pair
    a, b = headers(keys), headers(keys, "beta")
    paths = []
    for endpoint, payload, extra in [
        (ARTIFACTS, TEMPLATE, ""),
        (REPLAYS, {"case_id": "R10"}, ""),
        ("/v1/reviews", None, "/seats/a"),
        ("/v1/releases", {"case_id": "R10"}, ""),
    ]:
        res = client.post(endpoint, json=payload, headers=a)
        assert res.is_success, res.text[:120]
        path = endpoint + "/" + res.json()["id"] + extra
        assert client.get(path, headers=a).status_code == 200
        assert client.get(path, headers=b).status_code == 404
        paths.append(path)
    assert (
        client.put(
            "/v1/aliases/dev",
            headers=b,
            json={"prompt_id": paths[0].split("/")[-1], "revision": 0},
        ).status_code
        == 404
    )
    assert (
        client.post(
            "/v1/releases", headers=b, json={"case_id": "R10", "review_id": paths[2].split("/")[3]}
        ).status_code
        == 404
    )
    with engine.connect() as conn:
        for table in (
            db.registry_objects,
            db.registry_events,
            db.state_replays,
            db.review_rounds,
            db.release_events,
        ):
            assert not conn.scalar(
                select(func.count()).select_from(table).where(table.c.project_id == "beta")
            )
    other = client.post(ARTIFACTS, json=TEMPLATE, headers=b).json()["id"]
    assert not paths[0].endswith(other)
    assert client.get(ARTIFACTS + "/" + other, headers=a).status_code == 404


def test_different_projects_can_submit_the_same_request_key(pair):
    client, keys = pair
    paths = []
    for name in keys:
        auth = headers(keys, name)
        result = client.post(
            "/v1/experiments", json=EXPERIMENT, headers=auth | {"Idempotency-Key": "shared"}
        )
        assert result.status_code == 202
        path = result.json()["status_url"]
        paths.append(path)
        assert client.get(path, headers=auth).json()["status"] == "completed"
        assert len(client.get("/v1/experiments/runs", headers=auth).json()["items"]) == 1
    assert paths[0] != paths[1]
    for name, path in zip(keys, reversed(paths), strict=True):
        assert client.get(path, headers=headers(keys, name)).status_code == 404
        assert client.post(path + "/cancel", headers=headers(keys, name)).status_code == 404


def test_scoped_worker_and_fenced_completion(engine, monkeypatch):
    keys = keyring("alpha", "beta")
    monkeypatch.setenv("RR_WORKER_MODE", "external")
    monkeypatch.setenv("RR_PROJECT_KEYS", json.dumps(keys))
    ids = []
    with TestClient(create_app(engine)) as client:
        for name in keys:
            with store.project(name), engine.begin() as conn:
                store.seed(conn)
            result = client.post(
                "/v1/experiments",
                json=EXPERIMENT,
                headers=headers(keys, name) | {"Idempotency-Key": "common"},
            )
            ids.append(result.json()["experiment_id"])
        assert not jobs.perform_for("alpha", engine, ids[1])
        assert jobs.perform_for("alpha", engine)
        with store.project("beta"), engine.begin() as conn:
            ticket = queue.claim(conn)
            assert ticket.job_id == ids[1] and ticket.attempt == 1
        with store.project("alpha"), engine.begin() as conn:
            assert not queue.finish(conn, ticket, {"status": "failed"})
        with store.project("beta"), engine.begin() as conn:
            foreign = queue.Ticket(ticket.job_id, ticket.attempt, "alpha")
            assert not queue.finish(conn, foreign, {"status": "failed"})
            assert queue.finish(conn, ticket, {"status": "failed"})
        for name, key, status in zip(keys, ids, ("completed", "failed"), strict=True):
            res = client.get("/v1/experiments/runs/" + key, headers=headers(keys, name))
            assert res.json()["status"] == status
    assert store.project_id() == "commerce"


def test_registry_limit_is_separate(engine, monkeypatch):
    keys = keyring("alpha", "beta")
    monkeypatch.setenv("RR_REGISTRY_RPM", "1")
    monkeypatch.setenv("RR_PROJECT_KEYS", json.dumps(keys))
    with engine.begin() as conn:
        for name in keys:
            with store.project(name):
                store.seed(conn)
    with TestClient(create_app(engine)) as client:
        for name in keys:
            for status in (200, 429):
                assert (
                    client.get("/v1/registry", headers=headers(keys, name)).status_code == status
                )


def test_scope_resets_on_error():
    with store.project("alpha"):
        with pytest.raises(RuntimeError), store.project("beta"):
            assert store.project_id() == "beta"
            raise RuntimeError
        assert store.project_id() == "alpha"
    assert store.project_id() == "commerce"


@pytest.mark.parametrize("path", ["rollout", "rollout-contrast", "api-timing", "recovery"])
def test_frozen_captures_are_readable_independent_of_active_scope(pair, path):
    client, keys = pair
    response = client.get("/v1/experiments/" + path, headers=headers(keys, "beta"))
    assert response.status_code == 200


@pytest.mark.skipif(not os.getenv("DATABASE_URL"), reason="requires a migrated database")
def test_interleaved_requests_on_configured_adapter(monkeypatch):
    engine = db.make_engine()
    names = ["proj-" + uuid4().hex for _ in range(2)]
    keys = keyring(*names)
    monkeypatch.setenv("RR_PROJECT_KEYS", json.dumps(keys))
    try:
        with engine.begin() as conn:
            for name in names:
                with store.project(name):
                    store.seed(conn)
        barrier = Barrier(2, timeout=15)
        original = store.workspace

        def overlap(conn):
            before = store.project_id()
            barrier.wait()
            assert store.project_id() == before
            return original(conn)

        monkeypatch.setattr(store, "workspace", overlap)
        with TestClient(create_app(engine)) as client, ThreadPoolExecutor(2) as pool:

            def read(name):
                r = client.get(WORKSPACE, headers=headers(keys, name))
                assert r.status_code == 200
                return r.headers["X-Project"]

            assert list(pool.map(read, names * 3)) == names * 3
            monkeypatch.setattr(store, "workspace", original)

            def create(name):
                r = client.post(ARTIFACTS, headers=headers(keys, name), json=TEMPLATE)
                assert r.status_code == 201
                return r.json()["id"]

            ids = list(pool.map(create, names * 3))
            assert ids == ids[:2] * 3 and ids[0] != ids[1]
            for i, name in enumerate(names):
                assert (
                    client.get(
                        ARTIFACTS + "/" + ids[1 - i], headers=headers(keys, name)
                    ).status_code
                    == 404
                )
    finally:
        # Remove only the two private fixture namespaces created by this test.
        with engine.begin() as conn:
            for table in reversed(db.metadata.sorted_tables):
                column = table.c.id if table is db.projects else table.c.project_id
                conn.execute(table.delete().where(column.in_(names)))
        engine.dispose()


def test_protected_commerce_cannot_reopen_without_credentials(engine, monkeypatch):
    keys = keyring("commerce")
    monkeypatch.setenv("RR_PROJECT_KEYS", json.dumps(keys))
    with engine.begin() as conn:
        assert store.seed(conn, require_auth=True) == "unchanged"
    with TestClient(create_app(engine)) as client:
        assert client.get(WORKSPACE, headers=headers(keys, "commerce")).status_code == 200
    monkeypatch.delenv("RR_PROJECT_KEYS")
    with engine.begin() as conn:
        store.seed(conn)
    with TestClient(create_app(engine)) as client:
        assert client.get(WORKSPACE).status_code == 403
        assert client.post("/v1/reviews").status_code == 403
        assert client.get("/v1/registry").status_code == 403


def test_legacy_server_does_not_open_after_provisioning(engine):
    with TestClient(create_app(engine)) as client:
        assert client.get(WORKSPACE).status_code == 200
        with engine.begin() as conn:
            store.seed(conn, require_auth=True)
        assert client.get(WORKSPACE).status_code == 403


def test_standalone_worker_requires_explicit_project_for_protected_database(engine, monkeypatch):
    import subprocess
    import sys

    keys = keyring("commerce", "beta")
    monkeypatch.setenv("RR_WORKER_MODE", "external")
    monkeypatch.setenv("RR_PROJECT_KEYS", json.dumps(keys))
    with engine.begin() as conn:
        for name in keys:
            with store.project(name):
                store.seed(conn, require_auth=True)
    with TestClient(create_app(engine)) as client:
        paths = {}
        for name in keys:
            response = client.post(
                "/v1/experiments",
                json=EXPERIMENT,
                headers=headers(keys, name) | {"Idempotency-Key": "cli"},
            )
            paths[name] = response.json()["status_url"]
        cmd = [sys.executable, "-m", "rule_replay.worker", "--once"]
        env = {**os.environ, "DATABASE_URL": str(engine.url)}
        del env["RR_PROJECT_KEYS"]
        assert subprocess.run(cmd, env=env, timeout=20, capture_output=True).returncode == 2
        subprocess.run(cmd + ["--project", "beta"], env=env, timeout=20, check=True)
        for name, expected in (("commerce", "queued"), ("beta", "completed")):
            assert (
                client.get(paths[name], headers=headers(keys, name)).json()["status"] == expected
            )
