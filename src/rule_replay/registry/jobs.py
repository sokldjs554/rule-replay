"""Score two narrow trace contracts. Tool calls never stand in for observed writes."""

from typing import Annotated, Literal, Self

from fastapi import HTTPException
from pydantic import Field, StrictInt, model_validator
from sqlalchemy import Engine

from rule_replay import db, store
from rule_replay.compare.state import Snapshot, compare_state
from rule_replay.models import Contract, Key, Outcome
from rule_replay.policy.document import digest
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
    body, _, _ = trace(conn, job.trace_id)
    if dataset_status(conn, body.dataset_id)["status"] != "approved":
        raise HTTPException(409, "사용 중지된 데이터 판본입니다.")
    return put(
        conn, "job", {"trace_id": job.trace_id, "grader": "returns-verdict-v1"}, request_key=key
    )


def lookup(conn, key):
    row = conn.execute(
        store.selected(
            db.registry_objects, kind="result", id=digest([store.PROJECT, "result", key])
        )
    ).one_or_none()
    return checked(row) if row else None


def perform(database: Engine, key: str):
    # Deterministic CPU-only work. Concurrent attempts converge on one append-only result.
    with database.begin() as conn:
        if lookup(conn, key):
            return
        job = get(conn, "job", key)
        try:
            body, ds, _ = trace(conn, job["trace_id"])
            if dataset_status(conn, body.dataset_id)["status"] != "approved":
                result = {"status": "failed", "error": "dataset_retired"}
            elif any(span.status == "error" for span in body.spans):
                result = {"status": "failed", "error": "incomplete_trace"}
            else:
                evaluation = score(body, ds)
                if evaluation["version"] != job["grader"]:
                    raise ValueError("Mismatched grader")
                result = {"status": "completed", "evaluation": evaluation}
        except (ValueError, HTTPException):
            result = {"status": "failed", "error": "invalid_evidence"}
        put(conn, "result", result, request_key=key)


def status(conn, key):
    job = get(conn, "job", key)
    result = lookup(conn, key)
    return {
        "id": key,
        "trace_id": job["trace_id"],
        "status": result["status"] if result else "queued",
        "error": result.get("error") if result else None,
        "status_url": "/v1/evaluations/" + key,
    }
