"""Insert-only fixture queue. Never use app connection settings or contact a reviewer."""

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import astuple

from rule_replay.experiments.handoff_inputs import Stored, Ticket
from rule_replay.experiments.reconcile_pg import Postgres

SCHEMA = """CREATE TEMP TABLE handoff_68 (
    incident TEXT PRIMARY KEY,
    reason TEXT NOT NULL,
    retries INTEGER NOT NULL,
    evidence TEXT NOT NULL
)"""
INSERT = """INSERT INTO handoff_68 (incident,reason,retries,evidence)
    VALUES (?,?,?,?) ON CONFLICT (incident) DO NOTHING"""
SELECT = "SELECT incident,reason,retries,evidence FROM handoff_68"


class Queue:
    def __init__(self, db: sqlite3.Connection | Postgres):
        self.conn = db.actor if isinstance(db, Postgres) else db
        self.puts = 0
        self.pg = isinstance(db, Postgres)

    def execute(self, query, params=()):
        return self.conn.execute(query.replace("?", "%s") if self.pg else query, params)

    def put(self, ticket: Ticket) -> Stored:
        self.puts += 1
        inserted = self.execute(INSERT, astuple(ticket)).rowcount
        if inserted not in (0, 1):
            raise ValueError("대기열 저장 결과를 확인하세요.")
        return Stored(inserted == 1, self.get(ticket.incident))

    def get(self, incident: str) -> Ticket:
        row = self.execute(SELECT + " WHERE incident=?", (incident,)).fetchone()
        if row is None:
            raise ValueError("저장된 이관표를 찾지 못했습니다.")
        return Ticket(*row)

    def tickets(self) -> tuple[Ticket, ...]:
        return tuple(
            Ticket(*row) for row in self.execute(SELECT + " ORDER BY incident").fetchall()
        )


@contextmanager
def temporary_queue(pg: Postgres | None = None) -> Iterator[Queue]:
    db = pg if pg is not None else sqlite3.connect(":memory:", isolation_level=None)
    queue = Queue(db)
    try:
        queue.execute(SCHEMA)
        try:
            yield queue
        finally:
            queue.execute(
                "DROP TABLE pg_temp.handoff_68" if queue.pg else "DROP TABLE temp.handoff_68"
            )
    finally:
        if isinstance(db, sqlite3.Connection):
            db.close()
