"""Atomic leases. Each successful claim increments the fence, including crash recovery."""

from dataclasses import dataclass

from sqlalchemy import BigInteger, cast, extract, func, select
from sqlalchemy.dialects.postgresql import insert as postgres
from sqlalchemy.dialects.sqlite import insert as sqlite

from rule_replay import db, store
from rule_replay.registry.storage import put

table = db.evaluation_queue
q = table.c
LEASE = 30
LIMIT = 3
ACTIVE = ("queued", "running", "retry")


def now(conn):
    if conn.dialect.name == "postgresql":
        return conn.scalar(
            select(cast(func.floor(extract("epoch", func.clock_timestamp())), BigInteger))
        )
    return conn.scalar(select(cast(func.strftime("%s", "now"), BigInteger)))


@dataclass(frozen=True)
class Ticket:
    job_id: str
    attempt: int
    project_id: str


def schedule(conn, key):
    insert = postgres if conn.dialect.name == "postgresql" else sqlite
    conn.execute(
        insert(table)
        .values(
            project_id=store.project_id(), job_id=key, state="queued", attempt=0, due=now(conn)
        )
        .on_conflict_do_nothing()
    )


def claim(conn, key=None):
    at = now(conn)
    ready = (q.project_id == store.project_id()) & q.state.in_(ACTIVE) & (q.due <= at)
    candidate = select(q.job_id).where(ready).order_by(q.due, q.job_id).limit(1)
    if conn.dialect.name == "postgresql":
        candidate = candidate.with_for_update(skip_locked=True)
    target = key if key else candidate.scalar_subquery()
    row = conn.execute(
        table.update()
        .where(ready, q.job_id == target)
        .values(state="running", attempt=q.attempt + 1, due=at + LEASE)
        .returning(q.job_id, q.attempt)
    ).first()
    if not row:
        return None
    ticket = Ticket(*row, store.project_id())
    if ticket.attempt > LIMIT:
        finish(conn, ticket, {"status": "failed", "error": "worker_lost"})
        return None
    return ticket


def finish(conn, ticket, result=None):
    """None signals a temporary failure. Publish result and terminal state together."""
    if ticket.project_id != store.project_id():
        return False
    at = now(conn)
    if result is None and ticket.attempt >= LIMIT:
        result = {"status": "failed", "error": "retry_exhausted"}
    values = (
        {"state": result["status"], "due": 0, "error": result.get("error")}
        if result
        else {"state": "retry", "due": at + 2 ** (ticket.attempt - 1), "error": "temporary"}
    )
    accepted = conn.scalar(
        table.update()
        .where(
            q.project_id == store.project_id(),
            q.job_id == ticket.job_id,
            q.attempt == ticket.attempt,
            q.state == "running",
            q.due > at,
        )
        .values(**values)
        .returning(q.job_id)
    )
    if not accepted:
        return False
    if result:
        put(conn, "result", result, request_key=ticket.job_id)
    return True
