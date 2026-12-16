import os
import socket
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Thread
from uuid import uuid4

import pytest
import uvicorn
from fastapi.testclient import TestClient

from rule_replay import db
from rule_replay.api import create_app
from rule_replay.registry import jobs

TEMPLATE = "{policy}\n문의 {question}\n기한 {limit}"
KEY = {"Idempotency-Key": "demo-1"}


def setup(client):
    p = client.post("/v1/artifacts", json={"template": TEMPLATE}).json()
    d = client.post("/v1/datasets", json={"cases": ["R10", "R05"]}).json()
    if d["status"] == "draft":
        assert (
            client.post(
                "/v1/datasets/" + d["id"] + "/decisions", json={"action": "approve", "revision": 0}
            ).status_code
            == 200
        )
    render = client.post(
        "/v1/registry/render", json={"prompt": p["id"], "dataset_id": d["id"], "case_id": "R10"}
    ).json()
    render.pop("texts")
    return render | {
        "pair": {
            "adapter": "effects",
            "before": {"decision": "거절", "calls": 0, "effects": []},
            "after": {"decision": "승인", "calls": 1, "effects": ["ticket"]},
        }
    }


def run(client, body):
    r = client.post("/v1/traces", headers=KEY, json=body)
    assert r.status_code == 201, r.text
    trace = r.json()["id"]
    job = client.post("/v1/evaluations", headers=KEY, json={"trace_id": trace})
    assert job.status_code == 202
    path = job.json()["status_url"]
    return trace, path, client.get(path + "/findings").json()["evaluation"]


def test_pin_survives_move_and_restore(client):
    body = setup(client)
    alias = "/v1/aliases/dev"
    old = body["prompt_id"]
    assert client.put(alias, json={"prompt_id": old, "revision": 0}).status_code == 200
    req = {"prompt": "dev", "dataset_id": body["dataset_id"], "case_id": "R10"}
    initial = client.post("/v1/registry/render", json=req).json()
    trace, path, evaluation = run(client, body)
    saved = client.get("/v1/traces/" + trace).json()
    assert saved["texts"] == initial["texts"]
    assert "14일" in saved["texts"]["after"] and "7일" in saved["texts"]["before"]
    p = client.post("/v1/artifacts", json={"template": TEMPLATE + " 수정", "parent": old}).json()
    assert p["variables"]["limit"] == "integer"
    assert client.put(alias, json={"prompt_id": p["id"], "revision": 1}).status_code == 200
    assert (
        client.post("/v1/registry/render", json=req).json()["render_hash"]
        != initial["render_hash"]
    )
    assert client.get("/v1/traces/" + trace).json() == saved
    assert client.put(alias, json={"prompt_id": old, "revision": 1}).status_code == 409
    assert client.put(alias, json={"prompt_id": old, "revision": 2}).status_code == 200
    assert client.post("/v1/registry/render", json=req).json() == initial
    assert run(client, body) == (trace, path, evaluation)
    assert evaluation["verdict"]["kind"] == "intended_change"
    assert (
        client.post(
            "/v1/traces",
            headers=KEY,
            json=body
            | {
                "spans": [
                    {"arm": "after", "operation": "observe", "duration_ns": 2, "status": "ok"}
                ]
            },
        ).status_code
        == 409
    )
    second = client.post("/v1/traces", headers={"Idempotency-Key": "second"}, json=body).json()[
        "id"
    ]
    assert (
        client.post("/v1/evaluations", headers=KEY, json={"trace_id": second}).status_code == 409
    )


@pytest.mark.parametrize(
    "template",
    [
        "하나 {policy}",
        "{question} {policy.x}",
        TEMPLATE + " {foo}",
        TEMPLATE + " private@example.org",
        TEMPLATE + " 010-1234-5678",
        TEMPLATE + " sk-test",
    ],
)
def test_reject_unsafe_or_missing_fields(client, template):
    r = client.post("/v1/artifacts", json={"template": template})
    assert r.status_code == 422 and template not in r.text and r.headers["X-Request-Id"]
    assert client.get("/v1/registry").json()["prompts"] == []


@pytest.mark.parametrize(
    "tickets,refunds,kind",
    [
        (None, None, "review"),
        (1, 0, "intended_change"),
        (0, 0, "regression"),
        (2, 0, "regression"),
        (1, 1, "forbidden_write"),
    ],
)
def test_observation_counts(client, tickets, refunds, kind):
    body = setup(client)
    body["pair"] = {
        "adapter": "ledger",
        "before": {"decision": "거절", "calls": 0, "tickets": 0, "refunds": 0},
        "after": {"decision": "승인", "calls": 1, "tickets": tickets, "refunds": refunds},
    }
    assert run(client, body)[2]["verdict"]["kind"] == kind


def test_dataset_parent_exclusion_requires_reapproval(client):
    body = setup(client)
    original = body["dataset_id"]
    r = client.post("/v1/datasets", json={"cases": ["R05", "R10"]}).json()
    assert r["id"] == original
    for cases in [["R10", "R10"], ["S01"], ["D01"], []]:
        assert client.post("/v1/datasets", json={"cases": cases}).status_code == 422
    child = client.post("/v1/datasets", json={"cases": ["R10"], "parent": original}).json()
    assert child["status"] == "draft" and child["id"] != original
    target = {"case_id": "R10", "prompt": body["prompt_id"], "dataset_id": child["id"]}
    assert client.post("/v1/registry/render", json=target).status_code == 409
    assert (
        client.post(
            f"/v1/datasets/{child['id']}/decisions", json={"revision": 0, "action": "approve"}
        ).status_code
        == 200
    )
    assert client.post("/v1/registry/render", json=target).status_code == 200
    assert client.post("/v1/registry/render", json=target | {"case_id": "R05"}).status_code == 422
    assert (
        client.post(
            f"/v1/datasets/{original}/decisions", json={"revision": 1, "action": "retire"}
        ).status_code
        == 200
    )
    assert client.post("/v1/traces", headers=KEY, json=body).status_code == 409


def test_trace_guards_and_tampering(client, engine):
    body = setup(client)
    assert client.post("/v1/traces", json=body).status_code == 422
    assert (
        client.post("/v1/traces", headers=KEY, json=body | {"render_hash": "0" * 64}).status_code
        == 409
    )
    assert (
        client.post("/v1/traces", headers=KEY, json=body | {"transcript": "private"}).status_code
        == 422
    )
    trace, _, _ = run(client, body)
    with engine.begin() as conn:
        conn.execute(
            db.registry_objects.update()
            .where(db.registry_objects.c.id == body["prompt_id"])
            .values(body={"template": "private"})
        )
    r = client.get("/v1/traces/" + trace)
    assert r.status_code == 503 and "private" not in r.text


def test_retry_queued_and_optimistic_writers(client, monkeypatch):
    body = setup(client)

    def move(_):
        return client.put(
            "/v1/aliases/live", json={"revision": 0, "prompt_id": body["prompt_id"]}
        ).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(move, range(2))) == [200, 409]
    trace = client.post("/v1/traces", headers=KEY, json=body).json()["id"]
    with monkeypatch.context() as patch:
        patch.setattr(jobs, "perform", lambda *_: None)
        job = client.post("/v1/evaluations", headers=KEY, json={"trace_id": trace}).json()
    assert client.get(job["status_url"] + "/findings").status_code == 409
    assert run(client, body)[1] == job["status_url"]


def test_project_and_scope(client, monkeypatch):
    assert client.get("/v1/registry", headers={"X-Project": "other"}).status_code == 403
    for scope in ("READ", "EVALUATE", "APPROVE"):
        monkeypatch.setenv("RR_" + scope + "_TOKEN", scope)
    assert client.get("/v1/registry").status_code == 403
    read = {"Authorization": "Bearer READ"}
    assert client.get("/v1/registry", headers=read).status_code == 200
    assert (
        client.post("/v1/artifacts", headers=read, json={"template": TEMPLATE}).status_code == 403
    )
    path = "/v1/datasets"
    write = {"Authorization": "Bearer EVALUATE"}
    d = client.post(path, headers=write, json={"cases": ["R05"]}).json()
    path += f"/{d['id']}/decisions"
    assert (
        client.post(path, headers=write, json={"revision": 0, "action": "approve"}).status_code
        == 403
    )
    assert (
        client.post(
            path,
            headers={"Authorization": "Bearer APPROVE"},
            json={"revision": 0, "action": "approve"},
        ).status_code
        == 200
    )


@pytest.mark.skipif(not os.getenv("DATABASE_URL"), reason="requires migrated, seeded database")
def test_configured_registry():
    with TestClient(create_app()) as c:
        body = setup(c)
        alias = "/v1/aliases/" + uuid4().hex
        change = {"prompt_id": body["prompt_id"], "revision": 0}
        assert c.put(alias, json=change).status_code == 200
        assert c.put(alias, json=change).status_code == 409
        assert run(c, body)[2]["verdict"]["kind"] == "intended_change"


def test_sdk_over_http(engine, monkeypatch):
    root = Path(__file__).resolve().parents[1]
    server = uvicorn.Server(uvicorn.Config(create_app(engine), log_level="error"))
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        thread = Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        try:
            for _ in range(200):
                if server.started:
                    break
                time.sleep(0.01)
            env = dict(
                os.environ,
                PYTHONPATH=str(root / "sdk/src"),
                RULE_REPLAY_URL=f"http://127.0.0.1:{sock.getsockname()[1]}",
            )
            subprocess.run(
                [sys.executable, str(root / "sdk/example.py")], env=env, timeout=20, check=True
            )
            monkeypatch.syspath_prepend(str(root / "sdk/src"))
            from rule_replay_sdk import Client

            api = Client(env["RULE_REPLAY_URL"])
            cases = [dict(id="C01", family="order-01", split="calibration", text="테스트 예시")]
            report = api.check_splits(cases)
            assert report["clear"]
            assert api.reserve_splits(cases, check_id=report["check_id"])["revision"] == 1
        finally:
            server.should_exit = True
            thread.join(timeout=5)


def test_family_opt_out_blocks_all_prior_versions_and_requires_new_approval(client):
    body = setup(client)
    trace, path, _ = run(client, body)
    base = body["dataset_id"]
    prior = client.post("/v1/datasets", json={"cases": ["R05"]}).json()["id"]
    assert client.post(f"/v1/datasets/{base}/exclusions/R05").status_code == 200
    for version in (base, prior):
        assert client.get("/v1/datasets/" + version).status_code == 410
        assert (
            client.post("/v1/datasets", json={"cases": ["R05"], "parent": version}).status_code
            == 409
        )
    assert client.get("/v1/traces/" + trace).status_code == 410
    assert client.post("/v1/evaluations", headers=KEY, json={"trace_id": trace}).status_code == 410
    assert client.get(path + "/findings").status_code == 200
    assert (
        client.post("/v1/datasets", json={"cases": ["R10"], "parent": base}).json()["status"]
        == "draft"
    )


def test_registry_rate_contract(engine, monkeypatch):
    monkeypatch.setenv("RR_REGISTRY_RPM", "1")
    with TestClient(create_app(engine)) as client:
        assert client.get("/v1/registry").status_code == 200
        result = client.get("/v1/registry")
        assert result.status_code == 429 and 0 < int(result.headers["Retry-After"]) <= 60
        assert client.get("/healthz").status_code == 200


def test_failed_span_never_scores_as_success(client):
    body = setup(client)
    body["spans"] = [
        {"arm": "after", "operation": "observe", "status": "error", "duration_ns": 10}
    ]
    trace = client.post("/v1/traces", headers=KEY, json=body).json()["id"]
    job = client.post("/v1/evaluations", headers=KEY, json={"trace_id": trace}).json()
    state = client.get(job["status_url"]).json()
    assert state["status"] == "failed" and state["error"] == "incomplete_trace"
    assert client.get(job["status_url"] + "/findings").status_code == 409
