"""Three independent PostgreSQL sessions for the lab 65 synthetic order ledger."""

import os
import secrets
import subprocess
import time
from collections.abc import Iterator
from contextlib import contextmanager
from uuid import uuid4

import psycopg
from psycopg import sql

from rule_replay.experiments.reconcile_trial import Case, rival, snapshot
from rule_replay.experiments.reservation_inputs import Intent, State


class Postgres:
    def __init__(
        self, first: psycopg.Connection, actor: psycopg.Connection, observer: psycopg.Connection
    ):
        self.first, self.actor, self.observer = first, actor, observer
        self.table = sql.Identifier("rr65_" + uuid4().hex)

    def query(self, template: str):
        return sql.SQL(template).format(self.table)

    def _claim(self, db: psycopg.Connection, key: str) -> int:
        cursor = db.execute(
            self.query(
                "UPDATE {} SET owner=%s, revision=revision+1 "
                "WHERE binding=%s AND revision=%s AND owner IS NULL RETURNING revision"
            ),
            (key, self.item.binding, self.item.revision),
        )
        return len(cursor.fetchall())

    def start(self, item: Intent, case: Case) -> None:
        self.item, self.case = item, case
        self.writes = 0
        self.observer.execute(self.query("DELETE FROM {}"))
        self.observer.execute(
            self.query("INSERT INTO {} VALUES (%s,%s,NULL)"), (item.binding, item.revision)
        )
        self.first.execute("BEGIN")
        if self._claim(self.first, item.key) != 1:
            raise ValueError("최초 접수 조건이 다릅니다.")
        if case.start == "pending":
            return
        self.first.execute("COMMIT" if case.start == "commit" else "ROLLBACK")
        if case.start == "missing":
            self.first.execute(self.query("DELETE FROM {} WHERE binding=%s"), (item.binding,))
        elif case.start in ("advanced", "old", "rival"):
            state = snapshot(item, case.start)
            self.first.execute(
                self.query("UPDATE {} SET revision=%s,owner=%s WHERE binding=%s"),
                (state.revision, state.owner, item.binding),
            )

    def _read(self, db: psycopg.Connection, *, lock: bool) -> State | None:
        query = self.query("SELECT revision,owner FROM {} WHERE binding=%s")
        if lock:
            query += sql.SQL(" FOR UPDATE NOWAIT")
        row = db.execute(query, (self.item.binding,)).fetchone()
        return State(*row) if row else None

    def probe(self) -> State | None:
        # Autocommit releases this lock before the next call. The retry must still use CAS.
        try:
            return self._read(self.actor, lock=True)
        except psycopg.errors.LockNotAvailable as exc:
            raise BlockingIOError("진행 중인 트랜잭션") from exc

    def guarded_claim(self, *, rollback: bool) -> bool:
        """Lab 67. Hold the row lock through the original conditional UPDATE."""
        with self.actor.transaction(force_rollback=rollback):
            self.probe()  # FOR UPDATE NOWAIT, with lock contention translated to BlockingIOError
            return self._claim(self.actor, self.item.key) == 1

    def receipt(self) -> tuple[str, State | None]:
        """Read the committed row on the actor connection, apart from the final observer."""
        with self.actor.transaction():
            self.actor.execute("SET TRANSACTION READ ONLY")
            row = self.actor.execute(
                self.query(
                    "SELECT binding, revision, owner, pg_is_in_recovery() FROM {} WHERE binding=%s"
                ),
                (self.item.binding,),
            ).fetchone()
            if row is None:
                return self.item.binding, None
            if row[3]:
                raise ValueError("기준 원장 연결이 필요합니다.")
            return row[0], State(row[1], row[2])

    def observed_state(self) -> State | None:
        return self._read(self.observer, lock=False)

    def retry(self) -> None:
        effect = self.case.effect
        if effect == "none":
            raise ValueError("예정에 없던 재시도")
        if effect in ("race", "late"):
            key = rival(self.item) if effect == "race" else self.item.key
            if self._claim(self.first, key) != 1:
                raise ValueError("경쟁 조건 재현 실패")
        self.actor.execute("BEGIN")
        try:
            changed = self._claim(self.actor, self.item.key)
        except Exception:
            self.actor.execute("ROLLBACK")
            raise
        if effect == "lost-rollback":
            self.actor.execute("ROLLBACK")
        else:
            self.actor.execute("COMMIT")
            self.writes += changed
        if effect in ("lost-save", "lost-rollback"):
            raise TimeoutError("재시도 응답 유실")

    def finish(self) -> tuple[State | None, int]:
        if self.case.start == "pending":
            self.first.execute("ROLLBACK")
        return self._read(self.observer, lock=False), self.writes


@contextmanager
def sandbox(port: int, password: str = "") -> Iterator[Postgres]:
    """Local lab container or CI test service only. Never use app connection settings."""

    def connect():
        return psycopg.connect(
            host="127.0.0.1",
            port=port,
            user="ci",
            dbname="replay_test",
            password=password,
            autocommit=True,
            connect_timeout=5,
            options="-c statement_timeout=5000 -c lock_timeout=1000",
        )

    with connect() as observer:
        with connect() as first, connect() as actor:
            pg = Postgres(first, actor, observer)
            observer.execute(
                pg.query(
                    "CREATE TABLE {} (binding TEXT PRIMARY KEY,revision BIGINT NOT NULL,owner TEXT)"
                )
            )
            try:
                yield pg
            finally:
                # Release any unfinished transactions before removing only this random table.
                first.close()
                actor.close()
                observer.execute(pg.query("DROP TABLE {}"))


@contextmanager
def local_postgres() -> Iterator[Postgres]:
    """Start a disposable loopback-only PostgreSQL 17 instance. No app DB or volume."""
    secret = secrets.token_hex(24)

    def docker(*args):
        return subprocess.check_output(
            ["docker", *args], env={**os.environ, "POSTGRES_PASSWORD": secret}, text=True
        ).strip()

    cid = docker(
        "run",
        "--rm",
        "-d",
        "--tmpfs",
        "/var/lib/postgresql/data",
        "--publish",
        "127.0.0.1::5432",
        "-e",
        "POSTGRES_USER=ci",
        "-e",
        "POSTGRES_DB=replay_test",
        "-e",
        "POSTGRES_PASSWORD",
        "postgres:17-alpine",
    )
    try:
        port = int(docker("port", cid, "5432/tcp").rsplit(":", 1)[1])
        for _ in range(60):
            if (
                subprocess.run(
                    [
                        "docker",
                        "exec",
                        cid,
                        "pg_isready",
                        "-h",
                        "127.0.0.1",
                        "-U",
                        "ci",
                        "-d",
                        "replay_test",
                    ],
                    stdout=subprocess.DEVNULL,
                    check=False,
                ).returncode
                == 0
            ):
                break
            time.sleep(0.5)
        else:
            raise TimeoutError("PostgreSQL 시작 시간 초과")
        with sandbox(port, secret) as db:
            yield db
    finally:
        docker("stop", "--time", "3", cid)
