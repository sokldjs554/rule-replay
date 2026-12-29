"""Queue a recorded B/E comparison under a shared, simulated spending limit."""

import json
from typing import Literal

from fastapi import HTTPException
from sqlalchemy import Connection, select

from rule_replay import db, store
from rule_replay.experiments.benchmark import DATA, REPEATS
from rule_replay.experiments.budget import Event, check_budget
from rule_replay.experiments.quote import MicroUSD, Plan, Rates, estimate
from rule_replay.experiments.report import recorded_report
from rule_replay.models import Contract
from rule_replay.policy.document import digest
from rule_replay.registry import queue, splits
from rule_replay.registry.storage import Hash, checked, get, put

LIMIT = 1_000_000  # Project-wide simulation in microUSD. Never used for paid work.
PRESET = Plan(
    repeats=REPEATS,
    calls_per_run=1,
    retries=1,
    input_tokens=1000,
    output_tokens=250,
    baseline=Rates(input_nusd=1000, output_nusd=4000),
    candidate=Rates(input_nusd=2000, output_nusd=8000),
)


class Request(Contract):
    mode: Literal["recorded"]
    pair: Literal["BE"]
    capture: Hash
    cap_microusd: MicroUSD


def _guard(conn: Connection):
    # Serialize admission before inspecting holds. SQLite needs a write transaction
    # even when the first statement would otherwise be a SELECT.
    if conn.dialect.name == "sqlite":
        conn.exec_driver_sql("BEGIN IMMEDIATE")
    else:
        # NO KEY UPDATE serializes admissions but still permits the worker's
        # foreign-key check when it publishes a result while holding a queue row.
        conn.execute(
            select(db.projects.c.id)
            .where(db.projects.c.id == store.project_id())
            .with_for_update(key_share=True)
        ).one()


def _holds(conn: Connection):
    obj, q = db.registry_objects, db.evaluation_queue
    query = (
        store.selected(obj, kind="experiment")
        .join(q, (q.c.job_id == obj.c.id) & (q.c.project_id == obj.c.project_id))
        .where(q.c.state.in_(queue.ACTIVE))
    )
    return tuple(
        Event(row.id, "reserve", checked(row)["reserved_microusd"]) for row in conn.execute(query)
    )


def submit(conn: Connection, request: Request, key: str) -> str:
    _guard(conn)
    job_id = digest([store.project_id(), "experiment", key])
    body = request.model_dump(mode="json")
    row = conn.execute(store.selected(db.registry_objects, kind="experiment", id=job_id)).first()
    if row:
        if checked(row)["request"] != body:
            raise HTTPException(409, "같은 요청 키의 실험 조건이 달라졌습니다.")
        return job_id
    splits.guard(conn)
    raw = json.loads(DATA.joinpath("retrieval_runs.json").read_text(encoding="utf8"))
    quote = estimate(PRESET)
    if raw["digest"] != request.capture or raw["source"] != quote.source:
        raise HTTPException(409, "검색 기록이 변경됐습니다. 화면을 새로고침하세요.")
    amount = quote.max_microusd
    if amount > request.cap_microusd:
        raise HTTPException(409, "요청한 상한이 실험 예약액보다 작습니다.")
    if not check_budget(LIMIT, _holds(conn), amount).allowed:
        raise HTTPException(409, "다른 실험이 예산을 사용 중입니다. 완료 후 다시 시도하세요.")
    snapshot = {
        "request": body,
        "source": quote.source,
        "reserved_microusd": amount,
        "plan": PRESET.model_dump(mode="json"),
    }
    job_id = put(conn, "experiment", snapshot, request_key=key)
    queue.schedule(conn, job_id)
    return job_id


def compute(snapshot: dict):
    report = recorded_report()
    request = Request.model_validate(snapshot["request"])
    if report.capture.digest != request.capture or report.capture.source != snapshot["source"]:
        raise ValueError("Recorded experiment changed after submission")
    data = report.model_dump(mode="json", include={"comparisons", "paired_latency"})
    return {
        "status": "completed",
        "comparison": data["comparisons"][request.pair],
        "paired_latency": data["paired_latency"][request.pair],
    }


def status(conn: Connection, job_id: str):
    snapshot = get(conn, "experiment", job_id)
    row = conn.execute(store.selected(db.evaluation_queue, job_id=job_id)).one()
    active = row.state in queue.ACTIVE
    # No provider I/O is possible in recorded mode. Every terminal outcome
    # settles at zero in the same commit that publishes the queue result.
    result = {} if active else get(conn, "result", digest([store.project_id(), "result", job_id]))
    return {
        "experiment_id": job_id,
        "status_url": "/v1/experiments/runs/" + job_id,
        **snapshot["request"],
        "status": row.state,
        "attempt": min(row.attempt, queue.LIMIT),
        "reserved_microusd": snapshot["reserved_microusd"],
        "held_microusd": snapshot["reserved_microusd"] if active else 0,
        "charged_microusd": None if active else 0,
        "comparison": result.get("comparison"),
        # Legacy runs lack latency evidence. Do not backfill them from a newer capture.
        "paired_latency": result.get("paired_latency"),
        "error": result.get("error"),
    }


def cancel(conn: Connection, job_id: str):
    _guard(conn)
    get(conn, "experiment", job_id)
    q = db.evaluation_queue
    changed = conn.scalar(
        q.update()
        .where(
            q.c.project_id == store.project_id(),
            q.c.job_id == job_id,
            q.c.state.in_(("queued", "retry")),
        )
        .values(state="cancelled", due=0, error=None)
        .returning(q.c.job_id)
    )
    if changed:
        put(conn, "result", {"status": "cancelled"}, request_key=job_id)
    current = status(conn, job_id)
    if current["status"] != "cancelled":
        raise HTTPException(409, "대기 중인 실험만 취소할 수 있습니다.")
    return current


def recent(conn: Connection):
    """Show all active holds plus the most recent completed work."""
    # List and balance must refer to the same committed snapshot.
    if conn.dialect.name == "sqlite":
        conn.exec_driver_sql("BEGIN")
    else:
        conn.exec_driver_sql("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
    obj, q = db.registry_objects, db.evaluation_queue
    rows = conn.execute(
        select(obj.c.id)
        .join(q, (q.c.project_id == obj.c.project_id) & (q.c.job_id == obj.c.id))
        .where(obj.c.project_id == store.project_id(), obj.c.kind == "experiment")
        .order_by(q.c.state.in_(queue.ACTIVE).desc(), obj.c.created_ns.desc(), obj.c.id)
        .limit(5)
    ).all()
    items = [status(conn, row.id) for row in rows]
    return {
        "limit_microusd": LIMIT,
        "reservation_microusd": estimate(PRESET).max_microusd,
        "available_microusd": check_budget(LIMIT, _holds(conn), 0).available,
        "items": items,
    }
