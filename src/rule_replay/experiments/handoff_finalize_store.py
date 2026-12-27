"""A disposable, single-row projection. Only the closure marker is writable by the worker."""

import sqlite3
from collections.abc import Iterator
from contextlib import ExitStack, contextmanager
from uuid import uuid4

from rule_replay.experiments.handoff_finalize_inputs import Guard, Receipt, validate_guard
from rule_replay.experiments.handoff_inputs import Notice, Ticket
from rule_replay.experiments.reconcile_pg import Postgres
from rule_replay.experiments.reservation_inputs import State
from rule_replay.experiments.triage_inputs import Proof

COLUMNS = "incident,reason,retries,evidence,seq,action,binding,owner,revision,closed_at"


class Store:
    def __init__(self, actor, other, observer, table: str):
        self.actor, self.other, self.observer = actor, other, observer
        self.table = table

    def _execute(self, db, statement, params=()):
        # The table name comes only from the context manager's random local identifier.
        query = statement.replace("{table}", self.table)
        if not isinstance(db, sqlite3.Connection):
            query = query.replace("?", "%s")
        return db.execute(query, params)

    def seed(self, guard: Guard) -> None:
        validate_guard(guard)
        t = guard.ticket
        self._execute(
            self.observer,
            "INSERT INTO {table} VALUES (?,?,?,?,?,'recorded',?,?,?,NULL)",
            (
                t.incident,
                t.reason,
                t.retries,
                t.evidence,
                guard.through,
                guard.binding,
                guard.owner,
                guard.revision,
            ),
        )

    @staticmethod
    def _receipt(row) -> Receipt | None:
        if row is None:
            return None
        incident, reason, retries, evidence, seq, action, binding, owner, revision, marker = row
        latest = Notice(Ticket(incident, reason, retries, evidence), action)
        return Receipt(latest, seq, Proof(binding, "primary", State(revision, owner)), marker)

    def lookup(self, incident: str) -> Receipt | None:
        row = self._execute(
            self.observer, "SELECT " + COLUMNS + " FROM {table} WHERE incident=?", (incident,)
        ).fetchone()
        return self._receipt(row)

    def change(self, incident: str, *, reopen: bool) -> None:
        # Another connection commits between validation and the worker's attempt or lookup.
        edit = "seq=seq+1,action='hold'" if reopen else "revision=revision+1"
        if (
            self._execute(
                self.other, "UPDATE {table} SET " + edit + " WHERE incident=?", (incident,)
            ).rowcount
            != 1
        ):
            raise ValueError("변경할 사건이 없습니다.")

    def close(self, guard: Guard, *, peer=False, rollback=False) -> tuple[Receipt | None, int]:
        validate_guard(guard)
        t = guard.ticket
        db = self.other if peer else self.actor
        self._execute(db, "BEGIN")
        try:
            row = self._execute(
                db,
                "UPDATE {table} SET closed_at=seq WHERE incident=? AND reason=? AND retries=? "
                "AND evidence=? AND seq=? AND action='recorded' AND binding=? AND owner=? "
                "AND revision=? AND closed_at IS NULL RETURNING " + COLUMNS,
                (
                    t.incident,
                    t.reason,
                    t.retries,
                    t.evidence,
                    guard.through,
                    guard.binding,
                    guard.owner,
                    guard.revision,
                ),
            ).fetchone()
            self._execute(db, "ROLLBACK" if rollback else "COMMIT")
        except Exception:
            self._execute(db, "ROLLBACK")
            raise
        if row is None or rollback:
            return self.lookup(t.incident), 0
        return self._receipt(row), 1


@contextmanager
def projection(pg: Postgres | None = None) -> Iterator[Store]:
    name = "rr74_" + uuid4().hex
    with ExitStack() as stack:
        if pg is None:

            def connect():
                db = sqlite3.connect(
                    f"file:{name}?mode=memory&cache=shared", uri=True, isolation_level=None
                )
                stack.callback(db.close)
                return db

            store = Store(connect(), connect(), connect(), name)
        else:
            store = Store(pg.actor, pg.first, pg.observer, name)
        store._execute(
            store.observer,
            "CREATE TABLE {table} (incident TEXT PRIMARY KEY,reason TEXT NOT NULL,"
            "retries INTEGER NOT NULL,evidence TEXT NOT NULL,seq BIGINT NOT NULL,"
            "action TEXT NOT NULL,binding TEXT NOT NULL,owner TEXT NOT NULL,"
            "revision BIGINT NOT NULL,closed_at BIGINT)",
        )
        try:
            yield store
        finally:
            store._execute(store.observer, "DROP TABLE {table}")
