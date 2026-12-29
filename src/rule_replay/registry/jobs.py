"""Score two narrow trace contracts. Tool calls never stand in for observed writes."""

from typing import Annotated, Literal, Self

from fastapi import HTTPException
from pydantic import Field, StrictInt, model_validator
from sqlalchemy import Engine
from sqlalchemy.exc import OperationalError

from rule_replay import db, store
from rule_replay.adapters import desk
from rule_replay.compare.state import Snapshot, compare_state
from rule_replay.experiments import runs
from rule_replay.models import Contract, Key, Outcome
from rule_replay.policy.document import digest
from rule_replay.registry import queue, splits
from rule_replay.registry.catalog import dataset_status, pin, render
from rule_replay.registry.storage import Hash, checked, get, put
from rule_replay.verdict.evaluate import evaluate

Count = Annotated[StrictInt, Field(ge=0, le=100)]
Effect = Literal["ticket", "refund"]


class Observed(Contract):
    decision: Outcome
    calls: Count
    effects: list[Effect] | None = Field(max_length=100)


class Ledger(Contract):
    decision: Outcome
    calls: Count
    tickets: Count | None
    refunds: Count | None

    def effects(self):
        if self.tickets is None or self.refunds is None:
            return None
        return ["ticket"] * self.tickets + ["refund"] * self.refunds


class EffectsPair(Contract):
    adapter: Literal["effects"]
    before: Observed
    after: Observed


class LedgerPair(Contract):
    adapter: Literal["ledger"]
    before: Ledger
    after: Ledger


class Span(Contract):
    operation: Literal["lookup", "decision", "tool", "observe", "run"]
    arm: Literal["before", "after"]
    duration_ns: StrictInt = Field(ge=0, le=86400000000000)
    status: Literal["ok", "error"]


class Trace(Contract):
    prompt_id: Hash
    dataset_id: Hash
    case_id: Key
    render_hash: Hash
    pair: EffectsPair | LedgerPair = Field(discriminator="adapter")
    spans: list[Span] = Field(default_factory=list, max_length=100)

    @model_validator(mode="after")
    def consistent(self) -> Self:
        if isinstance(self.pair, LedgerPair):
            for arm in (self.pair.before, self.pair.after):
                if (arm.tickets is None) != (arm.refunds is None):
                    raise ValueError("Incomplete ledger")
        return self


class Job(Contract):
    trace_id: Hash


def submit(conn, body: Trace, key: str):
    target = pin(conn, body.prompt_id, body.dataset_id, body.case_id)
    if body.render_hash != target["render_hash"]:
        raise HTTPException(409, "렌더링한 프롬프트 버전을 확인하세요.")
    return put(conn, "trace", body.model_dump(mode="json"), request_key=key)


def trace(conn, key):
    body = Trace.model_validate(get(conn, "trace", key))
    ds = get(conn, "dataset", body.dataset_id)
    if dataset_status(conn, body.dataset_id)["status"] == "excluded":
        raise HTTPException(410, "사용 제외된 판본의 원문을 복원할 수 없습니다.")
    prompt = get(conn, "prompt", body.prompt_id)
    texts = render(prompt, ds, body.case_id)
    if digest(texts) != body.render_hash:
        raise ValueError("Render integrity")
    return body, ds, texts


def score(body: Trace, ds):
    pair = body.pair
    entry = ds["labels"][body.case_id]

    def arm(data, label):
        effects = data.effects() if isinstance(data, Ledger) else data.effects
        expected = Snapshot(
            "expected", {"decision": label}, effects=("ticket",) if label == "승인" else ()
        )
        observed = Snapshot(
            "observed",
            {"decision": data.decision},
            effects=None if effects is None else tuple(effects),
        )
        return expected, compare_state(expected, observed)

    before, old = arm(pair.before, entry["old"])
    after, new = arm(pair.after, entry["new"])
    return evaluate(before, after, old, new).model_dump(mode="json")


def enqueue(conn, job: Job, key: str):
    splits.guard(conn)
    record = get(conn, "trace", job.trace_id)
    grader = record.get("adapter")
    if grader != desk.VERSION:
        body, _, _ = trace(conn, job.trace_id)
        if dataset_status(conn, body.dataset_id)["status"] != "approved":
            raise HTTPException(409, "사용 중지된 데이터 판본입니다.")
        grader = "returns-verdict-v1"
    job_id = put(conn, "job", {"trace_id": job.trace_id, "grader": grader}, request_key=key)

    if not lookup(conn, job_id):
        queue.schedule(conn, job_id)
    return job_id


def lookup(conn, key):
    row = conn.execute(
        store.selected(
            db.registry_objects, kind="result", id=digest([store.project_id(), "result", key])
        )
    ).one_or_none()
    return checked(row) if row else None


def compute(conn, key):
    splits.guard(conn)
    row = conn.execute(store.selected(db.registry_objects, id=key)).one()
    if row.kind == "experiment":
        return runs.compute(checked(row))
    if row.kind != "job":
        raise ValueError("Unsupported work item")
    job = checked(row)
    if job["grader"] == desk.VERSION:
        return {
            "status": "completed",
            "evaluation": desk.evaluate(get(conn, "trace", job["trace_id"])),
        }
    body, ds, _ = trace(conn, job["trace_id"])
    if dataset_status(conn, body.dataset_id)["status"] != "approved":
        return {"status": "failed", "error": "dataset_retired"}
    if any(span.status == "error" for span in body.spans):
        return {"status": "failed", "error": "incomplete_trace"}
    evaluation = score(body, ds)
    if evaluation["version"] != job["grader"]:
        raise ValueError("Mismatched grader")
    return {"status": "completed", "evaluation": evaluation}


def perform_for(project_id: str, database: Engine, key: str | None = None):
    with store.project(project_id):
        return perform(database, key)


def perform(database: Engine, key: str | None = None):
    with database.begin() as conn:
        ticket = queue.claim(conn, key)
    if not ticket:
        return False
    try:
        with database.connect() as conn:
            result = compute(conn, ticket.job_id)
    except (TimeoutError, ConnectionError, OperationalError):
        result = None
    except (ValueError, HTTPException):
        result = {"status": "failed", "error": "invalid_evidence"}
    with database.begin() as conn:
        return queue.finish(conn, ticket, result)


def status(conn, key):
    job = get(conn, "job", key)
    entry = conn.execute(store.selected(db.evaluation_queue, job_id=key)).first()
    result = lookup(conn, key)
    return {
        "id": key,
        "trace_id": job["trace_id"],
        "status": result["status"] if result else (entry.state if entry else "queued"),
        "attempt": min(entry.attempt, queue.LIMIT) if entry else 0,
        "retry_at": entry.due if entry and entry.state == "retry" else None,
        "error": result.get("error") if result else None,
        "status_url": "/v1/evaluations/" + key,
    }
