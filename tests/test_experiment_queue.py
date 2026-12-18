import os
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from rule_replay import db, store
from rule_replay.api import create_app
from rule_replay.experiments.report import recorded_report
from rule_replay.registry import jobs, queue

URL = "/v1/experiments"
BODY = {
    "mode": "recorded",
    "pair": "BE",
    "capture": recorded_report().capture.digest,
    "cap_microusd": 396000,
}


def post(client, key="trial", **changes):
    return client.post(URL, json=BODY | changes, headers={"Idempotency-Key": key})


@pytest.fixture
def external(engine, monkeypatch):
    monkeypatch.setenv("RR_WORKER_MODE", "external")
    with TestClient(create_app(engine)) as client:
        yield client


def test_inline_replays_pinned_capture_once(client):
    response = post(client)
    assert response.status_code == 202
    item = response.json()
    assert item["status"] == "queued" and item["held_microusd"] == 396000
    result = client.get(item["status_url"]).json()
    assert result["status"] == "completed" and result["attempt"] == 1
    assert result["held_microusd"] == result["charged_microusd"] == 0
    assert result["capture"] == BODY["capture"]
    assert item["paired_latency"] is None
    latency = client.get(URL + "/returns").json()["paired_latency"]["BE"]
    assert result["paired_latency"] == latency
    assert client.get(URL + "/runs").json()["items"][0]["paired_latency"] == latency
    assert result["comparison"]["pairs"] == 33
    assert result["comparison"]["candidate"]["successes"] == 27
    assert post(client).json() == result
    assert post(client, cap_microusd=400000).status_code == 409
    assert client.post(item["status_url"] + "/cancel").status_code == 409


def test_pending_limit_cancel_and_resubmit(external, engine):
    first = post(external).json()
    assert post(external).json() == first
    assert post(external, "second").status_code == 202
    assert post(external, "third").status_code == 409
    ledger = external.get(URL + "/runs").json()
    assert ledger["limit_microusd"] == 1000000
    assert ledger["available_microusd"] == 208000
    assert ledger["reservation_microusd"] == 396000
    assert len(ledger["items"]) == 2
    cancel = first["status_url"] + "/cancel"
    for _ in range(2):
        item = external.post(cancel).json()
        assert item["status"] == "cancelled" and item["held_microusd"] == 0
    assert external.get(URL + "/runs").json()["available_microusd"] == 604000
    assert post(external).json() == item
    assert not jobs.perform(engine, first["experiment_id"])
    assert post(external, "third").status_code == 202


@pytest.mark.parametrize(
    ("changes", "status"),
    [
        ({"cap_microusd": 395999}, 409),
        ({"cap_microusd": True}, 422),
        ({"capture": "0" * 64}, 409),
        ({"budget": {"limit": 999999999}}, 422),
        ({"mode": "live"}, 422),
        ({"pair": "AB"}, 422),
        ({"held_microusd": 0}, 422),
    ],
)
def test_rejected_without_writes(client, engine, changes, status):
    assert post(client, **changes).status_code == status
    with engine.connect() as conn:
        assert not conn.execute(store.selected(db.registry_objects, kind="experiment")).first()
    assert post(client).status_code == 202


def test_request_key_required_and_scoped(client, monkeypatch):
    assert client.post(URL, json=BODY).status_code == 422
    monkeypatch.setenv("RR_READ_TOKEN", "reader")
    assert post(client).status_code == 403
    assert client.get(URL + "/runs/" + "0" * 64).status_code == 403
    assert client.post(URL + "/runs/" + "0" * 64 + "/cancel").status_code == 403


def test_running_cannot_be_cancelled_and_failure_releases(external, engine):
    request = post(external).json()
    key = request["experiment_id"]
    with engine.begin() as conn:
        ticket = queue.claim(conn, key)
    url = request["status_url"]
    assert external.post(url + "/cancel").status_code == 409
    assert external.get(url).json()["held_microusd"] == 396000
    with engine.begin() as conn:
        assert queue.finish(conn, ticket, {"status": "failed", "error": "worker_lost"})
    assert external.get(url).json()["held_microusd"] == 0


def test_concurrent_reservation(engine, external):
    with ThreadPoolExecutor(5) as pool:
        responses = list(pool.map(lambda i: post(external, str(i)), range(5)))
    assert sorted(r.status_code for r in responses) == [202, 202, 409, 409, 409]


@pytest.mark.skipif(not os.getenv("DATABASE_URL"), reason="requires migrated, seeded database")
def test_shared_ledger_race(monkeypatch):
    monkeypatch.setenv("RR_WORKER_MODE", "external")
    database = db.make_engine()
    try:
        with TestClient(create_app(database)) as client, ThreadPoolExecutor(4) as pool:
            key = uuid4().hex
            results = list(pool.map(lambda _: post(client, key), range(4)))
            assert all(r.status_code == 202 for r in results)
            assert len({r.json()["experiment_id"] for r in results}) == 1
            others = list(pool.map(lambda _: post(client, uuid4().hex), range(3)))
            assert sorted(r.status_code for r in others) == [202, 409, 409]
            current = client.get(URL + "/runs").json()
            assert current["available_microusd"] == 208000
            assert sum(row["held_microusd"] for row in current["items"]) == 792000
            for r in [results[0], *others]:
                if r.status_code == 202:
                    assert client.post(r.json()["status_url"] + "/cancel").status_code == 200
    finally:
        database.dispose()


def test_replaced_capture_cannot_publish(external, engine, monkeypatch):
    from rule_replay.experiments import runs

    item = post(external).json()
    report = recorded_report()
    replaced = report.capture.model_copy(update={"digest": "a" * 64})
    monkeypatch.setattr(
        runs, "recorded_report", lambda: report.model_copy(update={"capture": replaced})
    )
    assert jobs.perform(engine, item["experiment_id"])
    result = external.get(item["status_url"]).json()
    assert result["status"] == "failed" and result["comparison"] is None
    assert result["held_microusd"] == 0


def test_worker_loss_keeps_one_hold_until_terminal(external, engine, monkeypatch):
    clock = [0]
    monkeypatch.setattr(queue, "now", lambda _: clock[0])
    item = post(external).json()
    key = item["experiment_id"]
    for attempt in range(1, queue.LIMIT + 1):
        with engine.begin() as conn:
            ticket = queue.claim(conn, key)
            assert ticket.attempt == attempt
        clock[0] += queue.LEASE
        with engine.begin() as conn:
            assert not queue.finish(conn, ticket, {"status": "completed"})
        assert external.get(item["status_url"]).json()["held_microusd"] == 396000
    assert not jobs.perform(engine, key)
    result = external.get(item["status_url"]).json()
    assert result["status"] == "failed" and result["error"] == "worker_lost"
    assert result["held_microusd"] == 0


def test_no_partial_reservation_when_scheduling_fails(engine, monkeypatch):
    from rule_replay.experiments import runs

    def fail(*args):
        raise RuntimeError("interrupted")

    monkeypatch.setattr(queue, "schedule", fail)
    with pytest.raises(RuntimeError, match="interrupted"), engine.begin() as conn:
        runs.submit(conn, runs.Request.model_validate(BODY), "rollback")
    with engine.connect() as conn:
        assert not conn.execute(store.selected(db.registry_objects, kind="experiment")).first()


def test_legacy_run_does_not_acquire_new_latency_metrics(external, engine):
    item = post(external).json()
    report = recorded_report().model_dump(mode="json")
    old_result = {"status": "completed", "comparison": report["comparisons"]["BE"]}
    with engine.begin() as conn:
        ticket = queue.claim(conn, item["experiment_id"])
        assert queue.finish(conn, ticket, old_result)
    for row in (
        external.get(item["status_url"]).json(),
        external.get(URL + "/runs").json()["items"][0],
    ):
        assert row["comparison"] == old_result["comparison"]
        assert row["paired_latency"] is None
