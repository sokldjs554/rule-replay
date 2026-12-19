"""Closed-loop, local-only evaluation load. Never accepts a target URL."""

import argparse
import csv
import json
import os
import platform
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection, HTTPException
from importlib.metadata import version
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier, Lock
from time import perf_counter_ns, sleep
from unittest.mock import patch

from measure_api import RPM, loopback, prepare
from sqlalchemy import event, select

from rule_replay import db, store
from rule_replay.policy.document import digest
from rule_replay.registry import jobs

LEVELS = (1, 5, 20, 50, 100)
FIELDS = (
    "clients",
    "client",
    "sequence",
    "start_us",
    "response_us",
    "status",
    "worker_us",
    "finish_us",
)
DELAY_MS = 10


def stage(directory, clients, seconds, rpm=RPM, *, once=False, model=None):
    with TemporaryDirectory(dir=directory) as tmp:
        engine = db.make_engine(f"sqlite:///{Path(tmp).resolve()}/bench.db")
        try:
            db.metadata.create_all(engine)
            with engine.begin() as tx:
                store.seed(tx)
            with patch.dict(os.environ, {"RR_REGISTRY_RPM": str(rpm)}), loopback(engine) as setup:
                trace = prepare(setup)
                host, port = setup.host, setup.port
                setup.close()
                return exercise(
                    engine, host, port, trace, clients, seconds, once=once, model=model
                )
        finally:
            engine.dispose()


def exercise(engine, host, port, trace, clients, seconds, *, once, model):
    lock = Lock()
    occupied = peak = 0
    payload = json.dumps({"trace_id": trace}).encode()
    start = 0

    @event.listens_for(engine, "checkout")
    def checkout(*_):
        nonlocal occupied, peak
        with lock:
            occupied += 1
            peak = max(peak, occupied)

    @event.listens_for(engine, "checkin")
    def checkin(*_):
        nonlocal occupied
        with lock:
            occupied -= 1

    def begin():
        nonlocal start
        start = perf_counter_ns()

    ready = Barrier(clients, action=begin, timeout=30)

    def now():
        return (perf_counter_ns() - start) // 1000

    def work(key):
        dispatch = now()
        if model is None:
            sleep(DELAY_MS / 1000)
        else:
            model()
        if not jobs.perform(engine, key):
            raise RuntimeError("Evaluation did not run")
        return dispatch, now()

    def send(client):
        conn = HTTPConnection(host, port, timeout=30)
        rows = []
        try:
            conn.connect()
            ready.wait()
            while True:
                seq = len(rows) + 1
                key = f"load-{client}-{seq}"
                headers = {"Idempotency-Key": key, "Content-Type": "application/json"}
                sent = now()
                if sent >= seconds * 1_000_000:
                    break
                try:
                    conn.request("POST", "/v1/evaluations", payload, headers)
                    response = conn.getresponse()
                    data = response.read()
                    code = response.status
                except (OSError, HTTPException):
                    conn.close()
                    code = 0
                received = now()
                dispatch = finished = -1
                if code == 202:
                    job = json.loads(data)
                    if (
                        job["id"] != digest([store.PROJECT, "job", key])
                        or job["status"] != "queued"
                    ):
                        raise RuntimeError("Mismatched evaluation")
                    dispatch, finished = worker.submit(work, job["id"]).result(timeout=120)
                elif code == 429:
                    if not once:
                        sleep(min(60, max(1, int(response.getheader("Retry-After", "1")))))
                elif code == 0 or 500 <= code < 600:
                    sleep(0.1)
                else:
                    raise RuntimeError(f"Unexpected HTTP status {code}")
                rows.append((clients, client, seq, sent, received, code, dispatch, finished))
                if once:
                    break
            return rows
        finally:
            conn.close()

    with (
        ThreadPoolExecutor(max_workers=1) as worker,
        ThreadPoolExecutor(max_workers=clients) as pool,
    ):
        rows = [row for part in pool.map(send, range(1, clients + 1)) for row in part]
    peak_db = peak
    expected = {digest([store.PROJECT, "job", f"load-{r[1]}-{r[2]}"]) for r in rows if r[5] == 202}
    q = db.evaluation_queue.c
    with engine.connect() as conn:
        saved = conn.execute(select(q.job_id, q.state, q.attempt)).all()
    if {(key, "completed", 1) for key in expected} != set(saved):
        raise RuntimeError("Queue does not match accepted evaluations")
    return rows, dict(clients=clients, db_peak=peak_db, verified=len(saved))


def isolated_env():
    return {
        "RR_WORKER_MODE": "external",
        "RR_READ_TOKEN": "",
        "RR_EVALUATE_TOKEN": "",
        "RR_APPROVE_TOKEN": "",
    }


def measure(directory, smoke):
    directory.mkdir(parents=True, exist_ok=False)
    seconds = 1 if smoke else 300
    levels = (1, 5) if smoke else LEVELS
    stages = []
    with (
        patch.dict(os.environ, isolated_env()),
        (directory / "samples.csv").open("x", newline="") as file,
    ):
        writer = csv.writer(file, lineterminator="\n")
        writer.writerow(FIELDS)
        for level in levels:
            print(f"Starting {level} clients for {seconds}s", flush=True)
            rows, summary = stage(directory, level, seconds)
            writer.writerows(rows)
            file.flush()
            stages.append(summary)
            print(summary, len(rows), flush=True)
    info = dict(
        protocol="load-loopback-v1",
        seconds=seconds,
        stages=stages,
        rpm=RPM,
        delay_ms=DELAY_MS,
        workers=1,
        os=platform.system(),
        machine=platform.machine(),
        python=platform.python_version(),
        sqlite=sqlite3.sqlite_version,
        fastapi=version("fastapi"),
        uvicorn=version("uvicorn"),
        sqlalchemy=version("sqlalchemy"),
    )
    info["digest"] = digest([info, (directory / "samples.csv").read_text()])
    (directory / "metadata.json").write_text(json.dumps(info, indent=2) + "\n", encoding="utf8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--smoke", action="store_true", help="Check the harness at 1 and 5 clients only"
    )
    args = parser.parse_args()
    measure(args.output, args.smoke)
