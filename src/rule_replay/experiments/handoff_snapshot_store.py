"""Two isolated stores with independent autocommit reads and controlled mutations."""

import sqlite3
from collections.abc import Iterator
from contextlib import ExitStack, contextmanager
from typing import Literal

from rule_replay.experiments.handoff_inputs import Notice, Ticket
from rule_replay.experiments.handoff_snapshot_inputs import Head, validate_head
from rule_replay.experiments.reconcile_pg import Postgres
from rule_replay.experiments.reservation_inputs import State
from rule_replay.experiments.triage_inputs import Proof, validate_proof

Layout = Literal["sqlite", "postgres", "sqlite-pg", "pg-sqlite"]


def _query(db, query, params=()):
    if not isinstance(db, sqlite3.Connection):
        query = query.replace("?", "%s")
    return db.execute(query, params)


class Stores:
    def __init__(self, tickets, orders):
        self.tickets, self.orders = tickets, orders

    def seed(self, head: Head, proof: Proof) -> None:
        validate_head(head)
        validate_proof(proof)
        if proof.source != "primary" or proof.state is None:
            raise ValueError("원장 초기 상태가 필요합니다.")
        ticket = head.latest.ticket
        _query(
            self.tickets,
            "INSERT INTO rr75_tickets VALUES (?,?,?,?,?,?,?,?)",
            (
                ticket.incident,
                ticket.reason,
                ticket.retries,
                ticket.evidence,
                head.stamp,
                head.through,
                head.latest.action,
                head.closed_at,
            ),
        )
        _query(
            self.orders,
            "INSERT INTO rr75_orders VALUES (?,?,?)",
            (proof.binding, proof.state.revision, proof.state.owner),
        )

    def change_ticket(self, incident: str, marker: int | None, *, reopen=False) -> None:
        sql = (
            "UPDATE rr75_tickets SET stamp=stamp+1,closed_at=?,"
            "through=through+?,action=CASE WHEN ?=1 THEN 'hold' ELSE action END "
            "WHERE incident=?"
        )
        if _query(self.tickets, sql, (marker, int(reopen), int(reopen), incident)).rowcount != 1:
            raise ValueError("변경할 이관 사건이 없습니다.")

    def change_order(self, binding: str, owner: str) -> None:
        sql = "UPDATE rr75_orders SET revision=revision+1,owner=? WHERE binding=?"
        if _query(self.orders, sql, (owner, binding)).rowcount != 1:
            raise ValueError("변경할 주문이 없습니다.")

    def head(self, incident: str) -> Head:
        row = _query(
            self.tickets, "SELECT * FROM rr75_tickets WHERE incident=?", (incident,)
        ).fetchone()
        if row is None:
            raise ValueError("실험 이관표를 찾을 수 없습니다.")
        key, reason, retries, evidence, stamp, through, action, marker = row
        return Head(stamp, Notice(Ticket(key, reason, retries, evidence), action), through, marker)

    def order(self, binding: str) -> Proof:
        row = _query(
            self.orders, "SELECT revision,owner FROM rr75_orders WHERE binding=?", (binding,)
        ).fetchone()
        return Proof(binding, "primary", State(*row) if row else None)


@contextmanager
def stores(layout: Layout = "sqlite", pg: Postgres | None = None) -> Iterator[Stores]:
    """A private SQLite DB or one session-local PostgreSQL table per source."""
    if layout not in ("sqlite", "postgres", "sqlite-pg", "pg-sqlite") or (
        layout != "sqlite" and pg is None
    ):
        raise ValueError("저장소 구성과 일회용 PostgreSQL 연결을 확인하세요.")
    with ExitStack() as stack:

        def local():
            db = sqlite3.connect(":memory:", isolation_level=None)
            stack.callback(db.close)
            return db

        tickets = local() if layout in ("sqlite", "sqlite-pg") else pg.first
        orders = local() if layout in ("sqlite", "pg-sqlite") else pg.observer
        for db, name, columns in (
            (
                tickets,
                "rr75_tickets",
                "incident TEXT PRIMARY KEY,reason TEXT,retries INTEGER,evidence TEXT,stamp BIGINT,through BIGINT,action TEXT,closed_at BIGINT",
            ),
            (orders, "rr75_orders", "binding TEXT PRIMARY KEY,revision BIGINT,owner TEXT"),
        ):
            _query(db, f"CREATE TEMP TABLE {name} ({columns})")
            if not isinstance(db, sqlite3.Connection):
                stack.callback(db.execute, f"DROP TABLE pg_temp.{name}")
        yield Stores(tickets, orders)
