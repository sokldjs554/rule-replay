"""Exercise real queue leases against two disposable SQLite files per trial."""

import argparse
import json
import multiprocessing
import os
import platform
import socket
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic_ns, sleep

from sqlalchemy.exc import PendingRollbackError

from rule_replay import db, store
from rule_replay.policy.document import digest
from rule_replay.registry import catalog, jobs, queue

FAULTS = ("crash", "disconnect", "timeout", "duplicate")
EXIT_BEFORE_COMMIT = 74
TIMEOUT_MS = 50
POLL_MS = 100


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def prepare(engine, name):
    db.metadata.create_all(engine)
    with engine.begin() as conn:
        store.seed(conn)
        prompt = catalog.prompt(conn, catalog.Prompt(template="{policy} 문의 {question}"))
        dataset = catalog.dataset(conn, catalog.Dataset(cases=["R10"]))
        catalog.decide(conn, dataset, catalog.Action(action="approve", revision=0))
        fields = catalog.pin(conn, prompt, dataset, "R10")
        fields.pop("texts")
        pair = jobs.LedgerPair(
            adapter="ledger",
            before=jobs.Ledger(decision="거절", calls=0, tickets=0, refunds=0),
            after=jobs.Ledger(decision="승인", calls=1, tickets=1, refunds=0),
        )
        trace = jobs.submit(conn, jobs.Trace(**fields, pair=pair), name)
        return jobs.enqueue(conn, jobs.Job(trace_id=trace), name)


def receipt(path, key):
    """The inbox deduplicates deliveries. The effect table deliberately allows duplicates."""
    with closing(sqlite3.connect(path)) as conn, conn:
        conn.execute("CREATE TABLE IF NOT EXISTS inbox (event TEXT PRIMARY KEY)")
        conn.execute("CREATE TABLE IF NOT EXISTS effects (operation TEXT NOT NULL)")
        if not conn.execute("INSERT OR IGNORE INTO inbox VALUES (?)", (key,)).rowcount:
            return False
        conn.execute("INSERT INTO effects VALUES (?)", (key,))
        return True


def tickets(path, key):
    with closing(sqlite3.connect(path)) as conn:
        rows = conn.execute("SELECT operation FROM effects").fetchall()
        require(all(r == (key,) for r in rows), "Unexpected external operation")
        return len(rows)


def snapshot(engine, job):
    with engine.connect() as conn:
        row = conn.execute(store.selected(db.evaluation_queue, job_id=job)).one()
        result = jobs.lookup(conn, job)
        records = conn.execute(store.selected(db.registry_objects, kind="result")).all()
        require(len(records) == int(result is not None), "Mismatched result identity")
        if result:
            require(result == jobs.compute(conn, job), "Inconsistent evaluation")
        return row.state, row.attempt, len(records)


def stage_result(conn, ticket):
    result = jobs.compute(conn, ticket.job_id)
    require(
        result["status"] == "completed"
        and result["evaluation"]["verdict"]["kind"] == "intended_change",
        "Invalid control trace",
    )
    require(queue.finish(conn, ticket, result), "Lost claim")


def crash_child(url, job, path, operation, pipe):
    engine = db.make_engine(url)
    with engine.begin() as conn:
        ticket = queue.claim(conn, job)
    require(receipt(path, operation), "New ticket expected")
    with engine.begin() as conn:
        stage_result(conn, ticket)
        pipe.send(monotonic_ns())
        # This spawned worker only. No context-manager exit or orderly DB shutdown.
        os._exit(EXIT_BEFORE_COMMIT)


def crash(url, job, path, operation):
    context = multiprocessing.get_context("spawn")
    reader, writer = context.Pipe(duplex=False)
    with (
        reader,
        writer,
        closing(
            context.Process(target=crash_child, args=(url, job, path, operation, writer))
        ) as child,
    ):
        child.start()
        child.join(60)
        detected = monotonic_ns()
        if child.is_alive():
            child.kill()
            child.join()
            raise RuntimeError("Disposable worker did not exit")
        require(child.exitcode == EXIT_BEFORE_COMMIT, "Worker missed fault point")
        return reader.recv(), detected


def inject(engine, url, job, path, operation, fault):
    if fault == "crash":
        return crash(url, job, path, operation)
    with engine.begin() as conn:
        ticket = queue.claim(conn, job)
    require(receipt(path, operation), "New ticket expected")
    if fault == "disconnect":
        try:
            with engine.begin() as conn:
                stage_result(conn, ticket)
                start = monotonic_ns()
                conn.invalidate()  # physically close the transaction's DBAPI connection
                conn.exec_driver_sql("SELECT 1")
        except PendingRollbackError:
            return start, monotonic_ns()
    elif fault == "timeout":
        client, provider = socket.socketpair()
        with client, provider:
            client.settimeout(TIMEOUT_MS / 1000)
            start = monotonic_ns()
            try:
                client.recv(1)  # provider commits the ticket but withholds the ACK
            except TimeoutError:
                detected = monotonic_ns()
                with engine.begin() as conn:
                    require(queue.finish(conn, ticket, None), "Retry was not scheduled")
                return start, detected
    elif fault == "duplicate":
        with engine.begin() as conn:
            stage_result(conn, ticket)
        start = monotonic_ns()
        require(not receipt(path, operation), "Callback was applied twice")
        return start, monotonic_ns()
    raise RuntimeError("Fault was not observed")


def reclaim(engine, job, start):
    deadline = start + 150_000_000_000
    while monotonic_ns() < deadline:
        with engine.begin() as conn:
            ticket = queue.claim(conn, job)
        if ticket:
            return ticket
        sleep(POLL_MS / 1000)
    raise RuntimeError("Lease not recovered in 150s")


def trial(folder, fault, number):
    name = f"{fault}-{number}"
    with TemporaryDirectory(dir=folder) as tmp:
        url = f"sqlite:///{Path(tmp).resolve()}/queue.db"
        path = Path(tmp) / "provider.db"
        engine = db.make_engine(url)
        try:
            job = prepare(engine, name)
            operation = digest([name, "v8", "ticket"])
            start, detected = inject(engine, url, job, path, operation, fault)
            state, attempt, initial = snapshot(engine, job)
            observed = tickets(path, operation)
            require(attempt == 1 and observed == 1, "Missing initial effect")
            if fault != "duplicate":
                require(
                    state == ("retry" if fault == "timeout" else "running") and not initial,
                    "Uncommitted state escaped",
                )
                ticket = reclaim(engine, job, start)
                require(ticket.attempt == 2, "Bad recovery fence")
            ready = monotonic_ns()
            with engine.begin() as conn:
                original = queue.Ticket(job, 1, store.project_id())
                stale = queue.finish(conn, original, {"status": "failed"})
                require(not stale, "Late completion changed state")
                if fault != "duplicate":
                    # Reconcile with a fresh read before retrying any business operation.
                    require(tickets(path, operation) == 1, "Hold for manual review")
                    stage_result(conn, ticket)
            final, attempts, results = snapshot(engine, job)
            effects = tickets(path, operation)
            checked = monotonic_ns()
            require(final == "completed" and results == 1 and effects == 1, "Unverified ledger")
            return dict(
                fault=fault,
                number=number,
                job=job,
                operation=operation,
                detected_us=(detected - start) // 1000,
                ready_us=(ready - start) // 1000,
                checked_us=(checked - start) // 1000,
                initial_state=state,
                initial_results=initial,
                initial_tickets=observed,
                state=final,
                attempts=attempts,
                tickets=effects,
                results=results,
                stale_accepted=stale,
            )
        finally:
            engine.dispose()


def measure(folder, smoke):
    folder.mkdir(parents=True, exist_ok=False)
    count = 1 if smoke else 30
    plan = [(f, i) for i in range(1, count + 1) for f in FAULTS]
    with ThreadPoolExecutor(max_workers=10) as pool:
        pending = [pool.submit(trial, folder, f, i) for f, i in plan]
        rows = []
        for task in pending:
            row = task.result()
            print(row["fault"], row["number"], row["checked_us"], flush=True)
            rows.append(row)
    report = dict(
        protocol="recovery-sqlite-v1",
        lease_s=queue.LEASE,
        timeout_ms=TIMEOUT_MS,
        poll_ms=POLL_MS,
        python=platform.python_version(),
        sqlite=sqlite3.sqlite_version,
        system=platform.system(),
        rows=rows,
    )
    report["digest"] = digest(report)
    (folder / "recovery.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--smoke", action="store_true", help="One trial per fault")
    args = parser.parse_args()
    measure(args.output, args.smoke)
