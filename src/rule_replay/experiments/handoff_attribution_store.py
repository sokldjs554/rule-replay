"""Disposable receipt journal sharing the lab 77 conditional write transaction."""

from collections.abc import Iterator
from contextlib import contextmanager

from rule_replay.experiments.handoff_attribution_inputs import (
    Receipt,
    Snapshot,
    Ticket,
    binding,
    validate_ticket,
)
from rule_replay.experiments.handoff_promotion_inputs import Route
from rule_replay.experiments.handoff_promotion_store import Register, register
from rule_replay.experiments.reconcile_pg import Postgres


class Journal:
    def __init__(self, db: Register):
        self.db = db

    def switch(self, ticket: Ticket, *, peer=False, rollback=False) -> Route | None:
        validate_ticket(ticket)
        with self.db.transition(ticket.change, peer=peer, rollback=rollback) as (conn, route):
            if route is not None:
                self.db.execute(
                    conn,
                    "INSERT INTO {table}_log VALUES (?,?,?,?,?,?)",
                    (
                        ticket.operation,
                        binding(ticket.change),
                        route.bundle,
                        route.generation,
                        route.revision,
                        route.percent,
                    ),
                )
        return None if rollback else route

    def lookup(self, ticket: Ticket) -> Snapshot:
        """Read the route and the winner of the requested revision in a single statement."""
        validate_ticket(ticket)
        r = ticket.change.expected
        row = self.db.execute(
            self.db.observer,
            "SELECT s.bundle,s.generation,s.revision,s.percent,"
            "j.operation,j.binding,j.bundle,j.generation,j.revision,j.percent "
            "FROM {table} s LEFT JOIN {table}_log j "
            "ON j.bundle=? AND j.generation=? AND j.revision=? WHERE s.id=1",
            (r.bundle, r.generation, r.revision + 1),
        ).fetchone()
        if row is None:
            raise ValueError("기준 경로가 없습니다.")
        receipt = Receipt(row[4], row[5], Route(*row[6:])) if row[4] is not None else None
        return Snapshot("primary", Route(*row[:4]), receipt)


@contextmanager
def journal(pg: Postgres | None = None) -> Iterator[Journal]:
    with register(pg) as db:
        db.execute(
            db.observer,
            "CREATE TABLE {table}_log (operation TEXT PRIMARY KEY NOT NULL,binding TEXT NOT NULL,"
            "bundle TEXT NOT NULL,generation BIGINT NOT NULL,revision BIGINT NOT NULL,"
            "percent INTEGER NOT NULL,UNIQUE(bundle,generation,revision))",
        )
        try:
            yield Journal(db)
        finally:
            db.execute(db.observer, "DROP TABLE {table}_log")
