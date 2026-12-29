"""Project-scoped telemetry. Keep route templates and random request IDs only."""

from collections import defaultdict, deque
from math import ceil
from threading import Lock
from time import monotonic, time_ns
from typing import Literal

from sqlalchemy import Connection, func, select

from rule_replay import db, store
from rule_replay.experiments import runs
from rule_replay.models import Contract
from rule_replay.registry import catalog, jobs
from rule_replay.registry.storage import checked

WINDOW = 300
CAP = 512
STEP = 15


class Hit(Contract):
    id: str
    route: str
    status: int
    ms: float
    at_ms: int


class Bucket(Contract):
    count: int
    errors: int


class Traffic(Contract):
    requests: int
    client_errors: int
    server_errors: int
    p95_ms: float | None
    truncated: bool
    buckets: list[Bucket]
    recent: list[Hit]


class Coverage(Contract):
    sampled: int
    without_spans: int
    with_error: int


def coverage(conn: Connection) -> Coverage:
    c = db.registry_objects.c
    rows = conn.execute(
        store.selected(db.registry_objects, kind="trace")
        .where(c.body["pair"]["adapter"].as_string().in_(("effects", "ledger")))
        .order_by(c.created_ns.desc(), c.id)
        .limit(20)
    ).all()
    allowed = {}
    sampled = missing = failed = 0
    for row in rows:
        trace = jobs.Trace.model_validate(checked(row))
        key = trace.dataset_id
        if key not in allowed:
            allowed[key] = catalog.dataset_status(conn, key)["status"] != "excluded"
        if allowed[key]:
            sampled += 1
            missing += int(not trace.spans)
            failed += int(any(s.status == "error" for s in trace.spans))
    return Coverage(sampled=sampled, without_spans=missing, with_error=failed)


class Snapshot(Contract):
    traces: Coverage
    observed_ms: int
    http: Traffic
    queue: dict[str, int]
    alerts: dict[str, int]
    held_microusd: int
    limit_microusd: int
    release_evidence: Literal[False] = False


class Meter:
    """One ring per authenticated project per application instance."""

    def __init__(self):
        self._lock = Lock()
        self._hits = defaultdict(lambda: deque(maxlen=CAP + 1))

    def add(self, project: str, hit: Hit, end: float):
        with self._lock:
            self._hits[project].append((end, hit))

    def summary(self, project: str, now: float) -> Traffic:
        with self._lock:
            history = tuple(self._hits.get(project, ()))
        # The worker thread may capture the snapshot just before another request completes.
        rows = [(now - at, hit) for at, hit in history if 0 <= now - at <= WINDOW]
        recent = rows[-CAP:]
        counts = [0] * (WINDOW // STEP)
        failures = counts.copy()
        for age, hit in recent:
            slot = max(0, len(counts) - 1 - int(age // STEP))
            counts[slot] += 1
            failures[slot] += int(hit.status >= 500)
        times = sorted(hit.ms for _, hit in recent)
        return Traffic(
            requests=len(recent),
            client_errors=sum(400 <= hit.status < 500 for _, hit in recent),
            server_errors=sum(failures),
            p95_ms=times[ceil(len(times) * 0.95) - 1] if times else None,
            truncated=len(rows) > CAP,
            buckets=[Bucket(count=n, errors=e) for n, e in zip(counts, failures, strict=True)],
            recent=[hit for _, hit in reversed(recent[-20:])],
        )

    def record(self, route: str, identifier: str, status: int, started: float):
        end = monotonic()
        self.add(
            store.project_id(),
            Hit(
                id=identifier,
                route=route,
                status=status,
                ms=round((end - started) * 1000, 3),
                at_ms=time_ns() // 1_000_000,
            ),
            end,
        )

    def read(self, conn: Connection) -> Snapshot:
        # The budget reader opens a consistent transaction shared with the status counts.
        budget = runs.recent(conn)

        def grouped(column):
            query = (
                select(column, func.count())
                .where(column.table.c.project_id == store.project_id())
                .group_by(column)
            )
            return dict(conn.execute(query).all())

        return Snapshot(
            traces=coverage(conn),
            observed_ms=time_ns() // 1_000_000,
            http=self.summary(store.project_id(), monotonic()),
            queue=grouped(db.evaluation_queue.c.state),
            alerts=grouped(db.release_alerts.c.delivery),
            held_microusd=budget["limit_microusd"] - budget["available_microusd"],
            limit_microusd=budget["limit_microusd"],
        )
