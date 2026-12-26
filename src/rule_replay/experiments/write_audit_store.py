"""Observe row changes in the same transaction as the disposable order ledger."""

import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from uuid import uuid4

from psycopg import sql

from rule_replay.experiments import reconcile_trial as prior
from rule_replay.experiments.reconcile_pg import Postgres
from rule_replay.experiments.reservation_inputs import Intent, State
from rule_replay.experiments.write_audit_inputs import Actor, Image, Mutation

COLUMNS = """actor TEXT NOT NULL,
    old_id TEXT, old_rev BIGINT, old_owner TEXT,
    new_id TEXT, new_rev BIGINT, new_owner TEXT"""


def _image(binding, revision, owner) -> Image | None:
    return None if binding is None else Image(binding, State(revision, owner))


def _events(rows) -> tuple[Mutation, ...]:
    return tuple(Mutation(r[1], _image(*r[2:5]), _image(*r[5:8])) for r in rows)


class SQLite(prior.Script):
    """Use SQLite for actual commits. Lab 65 lock contention remains scripted."""

    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn
        self.actor = "agent"
        conn.create_function("writer", 0, lambda: self.actor)
        conn.execute(
            "CREATE TABLE ledger (binding TEXT PRIMARY KEY,revision INTEGER NOT NULL,owner TEXT)"
        )
        conn.execute("CREATE TABLE journal (seq INTEGER PRIMARY KEY," + COLUMNS + ")")
        for op in ("INSERT", "UPDATE", "DELETE"):
            old = "NULL,NULL,NULL" if op == "INSERT" else "old.binding,old.revision,old.owner"
            new = "NULL,NULL,NULL" if op == "DELETE" else "new.binding,new.revision,new.owner"
            conn.execute(f"""CREATE TRIGGER log_{op} AFTER {op} ON ledger BEGIN
                INSERT INTO journal VALUES (NULL,writer(),{old},{new}); END""")

    def start(self, item: Intent, case: prior.Case) -> None:
        self.item, self.case, self.writes = item, case, 0
        self.conn.execute("DELETE FROM ledger")
        initial = prior.snapshot(item, case.start)
        if initial is not None:
            self.conn.execute(
                "INSERT INTO ledger VALUES (?,?,?)",
                (item.binding, initial.revision, initial.owner),
            )
        self.conn.execute("DELETE FROM journal")

    @property
    def state(self) -> State | None:
        row = self.conn.execute(
            "SELECT revision,owner FROM ledger WHERE binding=?", (self.item.binding,)
        ).fetchone()
        return State(*row) if row else None

    @state.setter
    def state(self, value: State):
        # Lab 67's guarded recovery goes through the Script.state setter.
        if (
            self.write(
                "UPDATE {} SET revision=?,owner=? WHERE binding=?",
                (value.revision, value.owner, self.item.binding),
            )
            != 1
        ):
            raise ValueError("복구 대상 행을 확인하세요.")

    def write(
        self, statement: str, params: tuple, actor: Actor = "agent", *, rollback: bool = False
    ) -> int:
        self.actor = actor
        try:
            self.conn.execute("BEGIN")
            count = self.conn.execute(statement.format("ledger"), params).rowcount
            if not rollback:
                self.conn.commit()
            return count
        finally:
            self.conn.rollback()
            self.actor = "agent"

    def retry(self) -> None:
        effect = self.case.effect
        if effect == "none":
            raise ValueError("예정에 없던 재시도")
        item = self.item
        statement = "UPDATE {} SET owner=?,revision=revision+1 WHERE binding=? AND revision=? AND owner IS NULL"
        if effect in ("race", "late"):
            key = prior.rival(item) if effect == "race" else item.key
            if self.write(statement, (key, item.binding, item.revision), "other") != 1:
                raise ValueError("선접수 재현 실패")
        rollback = effect == "lost-rollback"
        count = self.write(statement, (item.key, item.binding, item.revision), rollback=rollback)
        self.writes = 0 if rollback else count
        if effect in ("lost-save", "lost-rollback"):
            raise TimeoutError("재시도 응답 유실")

    def events(self) -> tuple[Mutation, ...]:
        return _events(self.conn.execute("SELECT * FROM journal ORDER BY seq"))


class LoggedPostgres(Postgres):
    """A row trigger on the random sandbox table only. The observer reads committed entries."""

    def __init__(self, pg: Postgres):
        super().__init__(pg.first, pg.actor, pg.observer)
        self.table = pg.table
        self.log = sql.Identifier("rr70_log_" + uuid4().hex)
        self.fn = sql.Identifier("rr70_fn_" + uuid4().hex)

    @contextmanager
    def installed(self):
        execute = self.observer.execute
        with self.observer.transaction():
            execute(
                sql.SQL("CREATE TABLE {} (seq BIGSERIAL PRIMARY KEY," + COLUMNS + ")").format(
                    self.log
                )
            )
            execute(
                sql.SQL("""
                CREATE FUNCTION {}() RETURNS trigger LANGUAGE plpgsql AS $$
                BEGIN
                  INSERT INTO {} VALUES (DEFAULT,
                    CASE pg_backend_pid() WHEN {} THEN 'agent' WHEN {} THEN 'other' ELSE 'unknown' END,
                    OLD.binding, OLD.revision, OLD.owner, NEW.binding, NEW.revision, NEW.owner);
                  RETURN NULL;
                END $$""").format(
                    self.fn,
                    self.log,
                    sql.Literal(self.actor.info.backend_pid),
                    sql.Literal(self.first.info.backend_pid),
                )
            )
            execute(
                sql.SQL("""CREATE TRIGGER capture_70 AFTER INSERT OR UPDATE OR DELETE ON {}
                FOR EACH ROW EXECUTE FUNCTION {}()""").format(self.table, self.fn)
            )
        try:
            yield self
        finally:
            self.first.rollback()
            self.actor.rollback()
            with self.observer.transaction():
                execute(self.query("DROP TRIGGER capture_70 ON {}"))
                execute(sql.SQL("DROP FUNCTION {}()").format(self.fn))
                execute(sql.SQL("DROP TABLE {}").format(self.log))

    def start(self, item: Intent, case: prior.Case) -> None:
        super().start(item, case)
        # Remove only committed setup entries. A pending first claim rolls back with its log.
        self.observer.execute(sql.SQL("DELETE FROM {}").format(self.log))

    def write(
        self, statement: str, params: tuple, actor: Actor = "agent", *, rollback: bool = False
    ) -> int:
        db = {"agent": self.actor, "other": self.first, "unknown": self.observer}[actor]
        with db.transaction(force_rollback=rollback):
            return db.execute(self.query(statement.replace("?", "%s")), params).rowcount

    def events(self) -> tuple[Mutation, ...]:
        return _events(
            self.observer.execute(sql.SQL("SELECT * FROM {} ORDER BY seq").format(self.log))
        )


Store = SQLite | LoggedPostgres


@contextmanager
def journal(pg: Postgres | None = None) -> Iterator[Store]:
    if pg is None:
        with closing(sqlite3.connect(":memory:", isolation_level=None)) as db:
            yield SQLite(db)
    else:
        with LoggedPostgres(pg).installed() as db:
            yield db
