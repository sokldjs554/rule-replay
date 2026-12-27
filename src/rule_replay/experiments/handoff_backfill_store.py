"""Disposable synthetic archive. Read the head and requested rows in one SQL statement."""

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager

from rule_replay.experiments.handoff_backfill_inputs import MAX_REPORTS, Patch
from rule_replay.experiments.handoff_closure_inputs import Update, validate_incident
from rule_replay.experiments.handoff_inputs import Notice, Ticket
from rule_replay.experiments.reconcile_pg import Postgres


class Archive:
    def __init__(self, connection, placeholder: str):
        self.db = connection
        self.param = placeholder

    def append(self, update: Update) -> None:
        ticket = update.notice.ticket
        values = (
            ticket.incident,
            update.seq,
            ticket.reason,
            ticket.retries,
            ticket.evidence,
            update.notice.action,
        )
        marks = ",".join([self.param] * len(values))
        self.db.execute(f"INSERT INTO rr73_reports VALUES ({marks})", values)

    def fetch(self, incident: str, seqs: tuple[int, ...]) -> Patch:
        validate_incident(incident)
        if not (
            isinstance(seqs, tuple)
            and 1 <= len(seqs) <= MAX_REPORTS
            and all(type(i) is int and 1 <= i <= 2**63 - 1 for i in seqs)
            and tuple(sorted(set(seqs))) == seqs
        ):
            raise ValueError("보관소 조회 순번을 확인하세요.")
        marks = ",".join([self.param] * len(seqs))
        rows = self.db.execute(
            f"""WITH source AS (SELECT * FROM rr73_reports WHERE incident={self.param})
                SELECT head.last_seq, s.seq, s.reason, s.retries, s.evidence, s.action
                FROM (SELECT max(seq) AS last_seq FROM source) AS head
                LEFT JOIN source s ON s.seq IN ({marks}) ORDER BY s.seq DESC""",
            (incident, *seqs),
        ).fetchall()
        return Patch(
            rows[0][0],
            tuple(
                Update(seq, Notice(Ticket(incident, reason, retries, evidence), action))
                for _, seq, reason, retries, evidence, action in rows
                if seq is not None
            ),
        )


@contextmanager
def archive(pg: Postgres | None = None) -> Iterator[Archive]:
    db = pg.observer if pg else sqlite3.connect(":memory:")
    try:
        db.execute(
            "CREATE TEMP TABLE rr73_reports (incident TEXT NOT NULL, seq BIGINT NOT NULL, "
            "reason TEXT NOT NULL, retries INTEGER NOT NULL, evidence TEXT NOT NULL, "
            "action TEXT NOT NULL, PRIMARY KEY (incident, seq))"
        )
        try:
            yield Archive(db, "%s" if pg else "?")
        finally:
            if pg:
                db.execute("DROP TABLE pg_temp.rr73_reports")
    finally:
        if not pg:
            db.close()
