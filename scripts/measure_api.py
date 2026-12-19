"""Measure an isolated, serial evaluation cycle over loopback HTTP/1.1."""

import argparse
import csv
import json
import os
import platform
import socket
import sqlite3
from contextlib import contextmanager
from http.client import HTTPConnection
from importlib.metadata import version
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from time import monotonic, perf_counter_ns, sleep
from unittest.mock import patch

import uvicorn

from rule_replay import db, store
from rule_replay.api import create_app
from rule_replay.policy.document import digest
from rule_replay.registry import jobs

FIELDS = ("round", "sequence", "submit_us", "status_us", "completion_us")
RPM = 200_000


@contextmanager
def loopback(database):
    # No configurable target. A benchmark must never write into a deployed registry.
    with socket.socket() as sock:
        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        sock.bind(("127.0.0.1", 0))
        config = uvicorn.Config(create_app(database), access_log=False, log_level="error")
        server = uvicorn.Server(config)
        thread = Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        conn = HTTPConnection(*sock.getsockname(), timeout=30)
        try:
            deadline = monotonic() + 15
            while not server.started:
                if not thread.is_alive() or monotonic() >= deadline:
                    raise RuntimeError("Local API did not start")
                sleep(0.01)
            yield conn
        finally:
            conn.close()
            server.should_exit = True
            thread.join(timeout=10)


def request(conn, path, status, body=None, key=None):
    headers = {"Content-Type": "application/json"}
    if key:
        headers["Idempotency-Key"] = key
    payload = None if body is None else json.dumps(body).encode()
    start = perf_counter_ns()
    conn.request("GET" if body is None else "POST", path, payload, headers)
    response = conn.getresponse()
    data = response.read()
    end = perf_counter_ns()
    if response.status != status:
        raise RuntimeError(f"HTTP {response.status}, expected {status} at {path}")
    return json.loads(data), start, end


def prepare(conn):
    prompt = request(
        conn, "/v1/artifacts", 201, {"template": "{policy}\n문의 {question}\n기한 {limit}"}
    )[0]
    dataset = request(conn, "/v1/datasets", 201, {"cases": ["R10", "R05"]})[0]["id"]
    request(conn, f"/v1/datasets/{dataset}/decisions", 200, {"action": "approve", "revision": 0})
    body = request(
        conn,
        "/v1/registry/render",
        200,
        {"prompt": prompt["id"], "dataset_id": dataset, "case_id": "R10"},
    )[0]
    body.pop("texts")
    body["pair"] = {
        "adapter": "effects",
        "before": {"decision": "거절", "calls": 0, "effects": []},
        "after": {"decision": "승인", "calls": 1, "effects": ["ticket"]},
    }
    return request(conn, "/v1/traces", 201, body, "sample")[0]["id"]


def cycle(conn, database, trace, key):
    job, start, accepted = request(conn, "/v1/evaluations", 202, {"trace_id": trace}, key)
    if job["id"] != digest([store.PROJECT, "job", key]) or job["status"] != "queued":
        raise RuntimeError("Expected a new queued job")
    if not jobs.perform(database, job["id"]):
        raise RuntimeError("Worker did not finish")
    result, poll, end = request(conn, "/v1/evaluations/" + job["id"], 200)
    if (
        result["id"] != job["id"]
        or result["trace_id"] != trace
        or result["status"] != "completed"
        or result["attempt"] != 1
    ):
        raise RuntimeError("Unexpected evaluation status")
    return (accepted - start) // 1000, (end - poll) // 1000, (end - start) // 1000


def measure(directory, rounds, warmup, count):
    directory.mkdir(parents=True, exist_ok=False)
    warmup_cycles = []
    env = {"RR_WORKER_MODE": "external", "RR_REGISTRY_RPM": str(RPM)}
    for scope in ("READ", "EVALUATE", "APPROVE"):
        env[f"RR_{scope}_TOKEN"] = ""
    with patch.dict(os.environ, env), (directory / "samples.csv").open("x", newline="") as file:
        writer = csv.writer(file, lineterminator="\n")
        writer.writerow(FIELDS)
        for run in range(1, rounds + 1):
            with TemporaryDirectory(dir=directory) as temp:
                database = db.make_engine(f"sqlite:///{Path(temp).resolve()}/bench.db")
                try:
                    db.metadata.create_all(database)
                    with database.begin() as tx:
                        store.seed(tx)
                    with loopback(database) as conn:
                        trace = prepare(conn)
                        started = monotonic()
                        n = 0
                        while monotonic() - started < warmup:
                            cycle(conn, database, trace, f"warm-{n}")
                            n += 1
                        warmup_cycles.append(n)
                        print(f"round {run}: {n} warm-up cycles", flush=True)
                        for i in range(1, count + 1):
                            writer.writerow((run, i, *cycle(conn, database, trace, f"trial-{i}")))
                            if i % 1000 == 0:
                                print(f"round {run}: {i} completed", flush=True)
                finally:
                    database.dispose()
    meta = dict(
        schema="evaluation-loopback-v1",
        rounds=rounds,
        warmup_seconds=warmup,
        warmup_cycles=warmup_cycles,
        count=count,
        rpm=RPM,
        python=platform.python_version(),
        os=platform.system(),
        machine=platform.machine(),
        sqlite=sqlite3.sqlite_version,
        fastapi=version("fastapi"),
        uvicorn=version("uvicorn"),
        sqlalchemy=version("sqlalchemy"),
        trace=trace,
    )
    meta["digest"] = digest([meta, (directory / "samples.csv").read_text()])
    (directory / "metadata.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--smoke", action="store_true", help="Only three cycles to verify the harness"
    )
    args = parser.parse_args()
    measure(args.output, *((1, 0, 3) if args.smoke else (3, 60, 10_000)))
