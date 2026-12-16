import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from rule_replay import db, store
from rule_replay.adapters import desk
from rule_replay.api import create_app
from rule_replay.registry import jobs, queue


def sample():
    return json.loads(store.data_file("whys_evidence"))["records"][0]


def enqueue(engine):
    with engine.begin() as conn:
        trace = desk.submit(conn, desk.Evidence.model_validate(sample()), uuid4().hex)
        key = uuid4().hex
        job = jobs.Job(trace_id=trace)
        first = jobs.enqueue(conn, job, key)
        assert jobs.enqueue(conn, job, key) == first
        return first


@pytest.mark.skipif(not os.getenv("DATABASE_URL"), reason="requires migrated, seeded database")
def test_two_consumers():
    db_engine = db.make_engine()
    try:
        key = enqueue(db_engine)
        with ThreadPoolExecutor(2) as pool:
            assert sorted(pool.map(lambda _: jobs.perform(db_engine, key), range(2))) == [
                False,
                True,
            ]
        with db_engine.connect() as conn:
            assert jobs.status(conn, key)["attempt"] == 1
            assert jobs.lookup(conn, key)["status"] == "completed"
    finally:
        db_engine.dispose()


@pytest.fixture
def clock(monkeypatch):
    time = [100]
    monkeypatch.setattr(queue, "now", lambda _: time[0])
    return time


def test_expired_result_cannot_overwrite_reclaimed_job(engine, clock):
    key = enqueue(engine)
    with engine.begin() as conn:
        old = queue.claim(conn)
        clock[0] += queue.LEASE
        assert not queue.finish(conn, old, {"status": "failed"})
        new = queue.claim(conn)
        assert new.attempt == 2
        assert not queue.finish(conn, old, {"status": "failed"})
        assert not jobs.lookup(conn, key)
        assert queue.finish(conn, new, jobs.compute(conn, key))
        assert not queue.finish(conn, old, {"status": "failed"})
        assert jobs.lookup(conn, key)["status"] == "completed"


def test_crash_budget(engine, clock):
    key = enqueue(engine)
    with engine.begin() as conn:
        for attempt in range(1, 4):
            assert queue.claim(conn, key).attempt == attempt
            clock[0] += queue.LEASE
        assert not queue.claim(conn, key)
        assert jobs.lookup(conn, key) == {"status": "failed", "error": "worker_lost"}


def test_timeout_backoff(engine, clock, monkeypatch):
    key = enqueue(engine)

    def timeout(*args):
        raise TimeoutError("private message")

    monkeypatch.setattr(jobs, "compute", timeout)
    for due in (101, 103):
        assert jobs.perform(engine)
        with engine.connect() as conn:
            assert jobs.status(conn, key)["retry_at"] == due
        assert not jobs.perform(engine)
        clock[0] = due
    assert jobs.perform(engine)
    assert not jobs.perform(engine)
    with engine.connect() as conn:
        assert jobs.lookup(conn, key) == {"status": "failed", "error": "retry_exhausted"}


def test_worker_process(engine, monkeypatch):
    monkeypatch.setenv("RR_WORKER_MODE", "external")
    headers = {"Idempotency-Key": "test-worker"}
    with TestClient(create_app(engine)) as client:
        response = client.post("/v1/integrations/five-whys/traces", json=sample(), headers=headers)
        trace = response.json()["id"]
        assert "contract" not in client.get("/v1/traces/" + trace).json()
        path = client.post("/v1/evaluations", json={"trace_id": trace}, headers=headers).json()[
            "status_url"
        ]
        assert client.get(path).json()["status"] == "queued"
        subprocess.run(
            [sys.executable, "-m", "rule_replay.worker", "--once"],
            check=True,
            timeout=20,
            env={**os.environ, "DATABASE_URL": str(engine.url)},
        )
        assert client.get(path).json()["status"] == "completed"
        result = client.get(path + "/findings").json()
        assert result["evaluation"]["verdict"] == {"kind": "matched"}


def test_upgrade_only_requeues_unfinished_jobs(engine, monkeypatch):
    from alembic import command
    from alembic.config import Config

    config = Config("alembic.ini")
    monkeypatch.setenv("DATABASE_URL", str(engine.url))
    done = enqueue(engine)
    assert jobs.perform(engine, done)
    pending = enqueue(engine)
    command.stamp(config, "head")
    command.downgrade(config, "b02a609fe765")
    command.upgrade(config, "head")
    with engine.connect() as conn:
        assert conn.execute(queue.table.select()).one().job_id == pending
        assert jobs.status(conn, done)["status"] == "completed"
    assert jobs.perform(engine, pending)
