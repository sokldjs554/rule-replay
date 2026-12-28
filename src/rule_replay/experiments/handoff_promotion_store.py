"""A disposable canary register. Only the simulated traffic percentage can be promoted."""

import sqlite3
from collections.abc import Iterator
from contextlib import ExitStack, contextmanager
from uuid import uuid4

from rule_replay.experiments.handoff_promotion_inputs import (
    Change,
    Review,
    Route,
    validate_change,
    validate_review,
)
from rule_replay.experiments.reconcile_pg import Postgres

FIELDS = "bundle,generation,revision,percent"


class Register:
    def __init__(self, worker, peer, observer, table):
        self.worker, self.peer, self.observer, self.table = worker, peer, observer, table
        self.writes = 0

    def execute(self, connection, statement, params=()):
        query = statement.replace("{table}", self.table)
        if not isinstance(connection, sqlite3.Connection):
            query = query.replace("?", "%s")
        return connection.execute(query, params)

    def seed(self, review: Review) -> Route:
        validate_review(review)
        q = review.request
        a = q.approval
        self.execute(
            self.observer,
            "INSERT INTO {table} VALUES (1,?,?,1,0,?,?,?,?,?,?)",
            (
                q.bundle,
                q.generation,
                q.author,
                q.now,
                a.bundle if a else None,
                a.generation if a else None,
                a.reviewer if a else None,
                a.approved_at if a else None,
            ),
        )
        return self.read()

    def read(self) -> Route:
        return Route(
            *self.execute(
                self.observer, "SELECT " + FIELDS + " FROM {table} WHERE id=1"
            ).fetchone()
        )

    def revoke(self):
        self.execute(self.peer, "UPDATE {table} SET reviewer=NULL,revision=revision+1 WHERE id=1")

    def advance_clock(self, seconds: int):
        if type(seconds) is not int or seconds <= 0:
            raise ValueError("경과 시간을 확인하세요.")
        self.execute(self.peer, "UPDATE {table} SET clock=clock+? WHERE id=1", (seconds,))

    def switch(self, change: Change, *, peer=False, rollback=False) -> Route | None:
        with self.transition(change, peer=peer, rollback=rollback) as (_, route):
            return None if rollback else route

    @contextmanager
    def transition(self, change: Change, *, peer=False, rollback=False):
        """Keep the guarded update and any dependent receipt in one transaction."""
        validate_change(change)
        r, a = change.expected, change.approval
        conn = self.peer if peer else self.worker
        self.execute(conn, "BEGIN")
        try:
            row = self.execute(
                conn,
                "UPDATE {table} SET percent=5,revision=revision+1 "
                "WHERE id=1 AND bundle=? AND generation=? AND revision=? AND percent=0 AND percent=? "
                "AND approved_bundle=bundle AND approved_generation=generation "
                "AND approved_bundle=? AND approved_generation=? AND reviewer=? AND approved_at=? "
                "AND reviewer<>author AND approved_at<=? AND clock>=? AND clock-approved_at<86400 "
                "RETURNING " + FIELDS,
                (
                    r.bundle,
                    r.generation,
                    r.revision,
                    r.percent,
                    a.bundle,
                    a.generation,
                    a.reviewer,
                    a.approved_at,
                    change.checked_at,
                    change.checked_at,
                ),
            ).fetchone()
            yield conn, Route(*row) if row else None
        except BaseException:
            self.execute(conn, "ROLLBACK")
            raise
        self.execute(conn, "ROLLBACK" if rollback else "COMMIT")
        if row is not None and not rollback and not peer:
            self.writes += 1


@contextmanager
def register(pg: Postgres | None = None) -> Iterator[Register]:
    name = "rr77_" + uuid4().hex
    with ExitStack() as stack:
        if pg is None:

            def connect():
                db = sqlite3.connect(
                    f"file:{name}?mode=memory&cache=shared", uri=True, isolation_level=None
                )
                stack.callback(db.close)
                return db

            db = Register(connect(), connect(), connect(), name)
        else:
            db = Register(pg.actor, pg.first, pg.observer, name)
        db.execute(
            db.observer,
            "CREATE TABLE {table} (id INTEGER PRIMARY KEY,bundle TEXT NOT NULL,"
            "generation BIGINT NOT NULL,revision BIGINT NOT NULL,percent INTEGER NOT NULL,"
            "author TEXT NOT NULL,clock BIGINT NOT NULL,approved_bundle TEXT,approved_generation BIGINT,"
            "reviewer TEXT,approved_at BIGINT)",
        )
        try:
            yield db
        finally:
            db.execute(db.observer, "DROP TABLE {table}")
