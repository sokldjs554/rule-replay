"""Quiet Recall. Replay one synthetic preference without exporting its value."""

import sqlite3
from contextlib import closing, contextmanager
from typing import Literal

from pydantic import Field, StrictInt, model_validator

from rule_replay.models import Contract
from rule_replay.policy.document import digest

Purpose = Literal["recommend", "support"]
Kind = Literal["grant", "withdraw", "schedule", "read", "reuse", "dispatch", "blocked", "delete"]
Observation = Literal["clear", "present", "unknown"]
Mode = Literal[
    "guarded",
    "late_read",
    "late_send",
    "old_job",
    "cache",
    "replay",
    "restore",
    "pending",
    "cancelled",
]

SCENARIOS: dict[Mode, str] = {
    "guarded": "철회 후 차단",
    "late_read": "철회 후 조회",
    "late_send": "철회 후 발송",
    "old_job": "재동의 후 옛 작업",
    "cache": "캐시 잔존",
    "replay": "재생 시 재등장",
    "restore": "복원 시 재등장",
    "pending": "공급사 응답 대기",
    "cancelled": "공급사 취소 확인",
}


class Event(Contract):
    seq: StrictInt = Field(gt=0)
    kind: Kind
    purpose: Purpose | None = None
    revision: StrictInt | None = Field(default=None, gt=0)

    @model_validator(mode="after")
    def check_scope(self):
        if self.kind == "delete":
            if self.purpose is not None or self.revision is not None:
                raise ValueError("삭제는 전체 목적에 적용합니다.")
        elif self.purpose is None or self.revision is None:
            raise ValueError("목적과 동의 버전이 필요합니다.")
        return self


class Proof(Contract):
    source: Observation
    index: Observation
    cache: Observation
    queue: Observation
    search: Observation
    replay: Observation
    restore: Observation
    provider: Observation


class Run(Contract):
    mode: Mode
    title: str
    events: tuple[Event, ...]
    proof: Proof


class Report(Contract):
    family: Literal["MEM-01"] = "MEM-01"
    scope: Literal["synthetic-consent"] = "synthetic-consent"
    release_evidence: Literal[False] = False
    runs: tuple[Run, ...]
    digest: str


@contextmanager
def _write(db: sqlite3.Connection):
    # A withdrawal and an authorization must acquire the same writer lock.
    with db:
        db.execute("BEGIN IMMEDIATE")
        yield


def _record(
    db: sqlite3.Connection, kind: Kind, purpose: Purpose | None = None, revision: int | None = None
):
    db.execute(
        "INSERT INTO events(kind,purpose,revision) VALUES (?,?,?)", (kind, purpose, revision)
    )


def _change(db: sqlite3.Connection, purpose: Purpose, allowed: bool):
    with _write(db):
        revision = db.execute(
            """INSERT INTO consent VALUES (?,1,?)
               ON CONFLICT(purpose) DO UPDATE SET revision=revision+1, allowed=excluded.allowed
               RETURNING revision""",
            (purpose, allowed),
        ).fetchone()[0]
        if not allowed:
            db.execute(
                "DELETE FROM copies WHERE purpose=? AND slot IN ('queue','cache')", (purpose,)
            )
        _record(db, "grant" if allowed else "withdraw", purpose, revision)


def _use(
    db: sqlite3.Connection,
    kind: Literal["schedule", "read", "reuse", "dispatch"],
    purpose: Purpose,
    revision: int,
    *,
    fault: bool = False,
):
    with _write(db):
        # Authorize live activity inside its transaction. Injected faults deliberately bypass this guard.
        permit = db.execute(
            """SELECT 1 FROM consent WHERE purpose=? AND revision=? AND allowed=1
               AND NOT EXISTS (SELECT 1 FROM tombstone)""",
            (purpose, revision),
        ).fetchone()
        if not permit and not fault:
            _record(db, "blocked", purpose, revision)
            return
        slot = "cache" if kind == "reuse" else "source"
        value = db.execute("SELECT value FROM copies WHERE slot=?", (slot,)).fetchone()[0]
        if kind == "schedule":
            db.executemany(
                "INSERT INTO copies VALUES (?,?,?,?)",
                [(s, purpose, revision, value) for s in ("cache", "queue")],
            )
        elif kind == "dispatch":
            db.execute("DELETE FROM copies WHERE slot='queue'")
            db.execute("INSERT INTO provider VALUES (?)", (value,))
        _record(db, kind, purpose, revision)


def _init(db: sqlite3.Connection):
    db.executescript("""
        CREATE TABLE consent(purpose TEXT PRIMARY KEY, revision INTEGER, allowed INTEGER);
        CREATE TABLE events(seq INTEGER PRIMARY KEY, kind TEXT, purpose TEXT, revision INTEGER);
        CREATE TABLE copies(slot TEXT PRIMARY KEY, purpose TEXT, revision INTEGER, value TEXT);
        CREATE TABLE tombstone(deleted INTEGER);
        CREATE TABLE provider(value TEXT);
        INSERT INTO copies VALUES ('source',NULL,NULL,'synthetic-only'),('index',NULL,NULL,'synthetic-only');
    """)


def _erase(db: sqlite3.Connection, mode: Mode) -> Proof:
    with _write(db):
        _record(db, "delete")
        db.execute("INSERT INTO tombstone VALUES(1)")
        db.execute("DELETE FROM copies WHERE slot != 'cache' OR ? != 'cache'", (mode,))
        if mode != "pending":
            db.execute("DELETE FROM provider")

    def probe(query: str, *args: str | int) -> Observation:
        return "present" if db.execute(query, args).fetchone() else "clear"

    def recover(slot: str, fault: bool) -> Observation:
        # Isolated reconstruction from a pre-delete copy. Never write back into the active store.
        return probe(
            """SELECT value FROM snapshot WHERE slot=?
                    AND (?=1 OR NOT EXISTS (SELECT 1 FROM tombstone))""",
            slot,
            int(fault),
        )

    return Proof(
        source=probe("SELECT value FROM copies WHERE slot='source'"),
        index=probe("SELECT value FROM copies WHERE slot='index'"),
        cache=probe("SELECT value FROM copies WHERE slot='cache'"),
        queue=probe("SELECT value FROM copies WHERE slot='queue'"),
        search=probe("SELECT value FROM copies WHERE slot IN ('index','cache')"),
        replay=recover("queue", mode == "replay"),
        restore=recover("source", mode == "restore"),
        provider="unknown" if mode == "pending" else probe("SELECT value FROM provider"),
    )


def _run(mode: Mode) -> Run:
    with closing(sqlite3.connect(":memory:", isolation_level=None)) as db:
        _init(db)
        _change(db, "support", True)
        _change(db, "recommend", True)
        _use(db, "schedule", "recommend", 1)
        db.execute("CREATE TABLE snapshot AS SELECT * FROM copies")
        # The worker has already leased the job before the customer can withdraw.
        job = db.execute("SELECT purpose,revision FROM copies WHERE slot='queue'").fetchone()
        if mode in ("pending", "cancelled"):
            _use(db, "dispatch", *job)
        _change(db, "recommend", False)
        _use(db, "read", "support", 1)
        if mode == "old_job":
            _change(db, "recommend", True)
        if mode == "cache":
            db.execute("INSERT INTO copies SELECT * FROM snapshot WHERE slot='cache'")
            _use(db, "reuse", *job, fault=True)
        if mode == "late_read":
            _use(db, "read", "recommend", 1, fault=True)
        if mode not in ("pending", "cancelled"):
            _use(db, "dispatch", *job, fault=mode in ("late_send", "old_job"))
        proof = _erase(db, mode)
        events = tuple(
            Event(seq=i, kind=k, purpose=p, revision=r)
            for i, k, p, r in db.execute("SELECT * FROM events ORDER BY seq")
        )
        return Run(mode=mode, title=SCENARIOS[mode], events=events, proof=proof)


def report() -> Report:
    runs = tuple(_run(mode) for mode in SCENARIOS)
    return Report(runs=runs, digest=digest(["MEM-01", [r.model_dump(mode="json") for r in runs]]))
