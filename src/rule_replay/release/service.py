"""Independent release drills. No operation here can mutate a production route."""

import time
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import APIRouter, HTTPException
from pydantic import Field, StrictInt
from sqlalchemy import Connection, Engine
from sqlalchemy.exc import IntegrityError

from rule_replay import db, store
from rule_replay.compare import replay
from rule_replay.compare.sandbox import SimulationRequest, UnsupportedSimulation
from rule_replay.models import Contract, Key
from rule_replay.policy.document import digest
from rule_replay.release import gate
from rule_replay.release.evidence import Evidence, collect

Hash = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
Action = Literal["verify", "approve", "canary", "rollback"]
Reason = Literal["manual", "incident", "telemetry_gap"]


class Start(SimulationRequest):
    review_id: Key | None = None


class Target(Contract):
    revision: Annotated[StrictInt, Field(ge=1)]
    bundle: Hash


class Review(Target):
    transition: Literal["manual_review"]


class Rollback(Target):
    reason: Reason
    restore: Literal["v7"]


class Event(Contract):
    action: Action
    review_id: Key | None = None
    at: int
    bundle: Hash
    previous: Hash | None
    decision: gate.Decision
    evidence: tuple[Hash, ...] = ()
    approval: gate.Approval | None = None
    reason: Reason | None = None


class Release(Contract):
    id: str
    revision: int
    generation: int
    evidence: Evidence
    history: tuple[Event, ...]
    decision: gate.Decision
    candidate_percent: int
    expires_at: int | None
    stale: bool
    scope: Literal["sandbox"] = "sandbox"


class Probe(Contract):
    conversation: Key
    case_id: Key


def now() -> int:
    return int(time.time())


def judge(
    proof: Evidence, approval: gate.Approval | None, at: int, generation: int
) -> gate.Decision:
    return gate.evaluate(
        gate.Request(
            bundle=proof.bundle,
            generation=generation,
            author="sandbox-author",
            now=at,
            approval=approval,
            required_change=proof.check("required_change"),
            forbidden_write=proof.check("forbidden_write"),
            privacy=proof.check("privacy"),
            false_completion=proof.check("false_completion"),
            known_critical=proof.check("known_critical"),
            complete=proof.complete,
            policy_confirmed=proof.review_confirmed and approval is not None,
            sufficient_sample=proof.sufficient_sample,
            lower_bound=proof.lower_bound,
        )
    )


def history(conn: Connection, release_id: str) -> tuple[Event, ...]:
    query = store.selected(db.release_events, release_id=release_id).order_by(
        db.release_events.c.revision
    )
    events = []
    previous = None
    for row in conn.execute(query):
        event = Event.model_validate(row.body)
        if (
            event.previous != previous
            or row.revision != len(events) + 1
            or digest([release_id, row.revision, row.body]) != row.digest
        ):
            raise ValueError("Release history mismatch")
        previous = row.digest
        events.append(event)
    if not events:
        raise HTTPException(404, "검증 기록이 없습니다.")
    return tuple(events)


def encode(event: Event):
    # Preserve hashes of pre-review histories when restoring old drills.
    return event.model_dump(
        mode="json", exclude={"review_id"} if event.review_id is None else set()
    )


def append(conn: Connection, release_id: str, revision: int, event: Event):
    body = encode(event)
    try:
        conn.execute(
            db.release_events.insert().values(
                project_id=store.PROJECT,
                release_id=release_id,
                revision=revision,
                body=body,
                digest=digest([release_id, revision, body]),
            )
        )
    except IntegrityError as exc:
        raise HTTPException(409, "다른 작업이 먼저 반영됐습니다. 다시 조회하세요.") from exc


def view(key: str, events: tuple[Event, ...], proof: Evidence, at: int) -> Release:
    latest = events[-1]
    generation = 2 if latest.action == "rollback" else 1
    approval = latest.approval
    decision = judge(proof, approval, at, generation)
    stale = events[0].bundle != proof.bundle
    return Release(
        id=key,
        revision=len(events),
        generation=generation,
        evidence=proof,
        history=events,
        decision=decision,
        stale=stale,
        expires_at=approval.approved_at + 86400 if approval else None,
        candidate_percent=5
        if latest.action == "canary" and decision.status == "pass" and not stale
        else 0,
    )


def verify(conn: Connection, body: Start) -> Release:
    request = SimulationRequest(**body.model_dump(exclude={"review_id"}))
    ws = store.workspace(conn)
    if request.baseline_fault != "none" or request.case_id not in {
        c.case_id for c in ws.oracle.labels
    }:
        raise HTTPException(422, "기준 실행과 사례를 확인하세요.")
    try:
        ids = tuple(
            replay.execute(
                conn,
                request
                if label.case_id == request.case_id
                else SimulationRequest(case_id=label.case_id),
            ).id
            for label in ws.oracle.labels
        )
    except UnsupportedSimulation as exc:
        raise HTTPException(422, "지원하지 않는 모의 실행 조건입니다.") from exc
    proof = collect(conn, ids, body.review_id)
    key = uuid4().hex
    at = now()
    first = Event(
        action="verify",
        review_id=body.review_id,
        at=at,
        bundle=proof.bundle,
        previous=None,
        evidence=ids,
        decision=judge(proof, None, at, 1),
    )
    append(conn, key, 1, first)
    return view(key, (first,), proof, at)


def transition(conn: Connection, key: str, action: Action, body: Target) -> Release:
    events = history(conn, key)
    latest = events[-1]
    if body.revision != len(events) or body.bundle != events[0].bundle:
        raise HTTPException(409, "검토한 버전과 현재 대상이 다릅니다.")
    if latest.action == "rollback" or (latest.action == "canary") != (action == "rollback"):
        raise HTTPException(409, "현재 단계에서 수행할 수 없는 작업입니다.")
    proof = collect(conn, events[0].evidence, events[0].review_id)
    at = now()
    approval = latest.approval
    if action == "approve":
        approval = gate.Approval(body.bundle, 1, "sandbox-reviewer", at)
    if action == "rollback":
        approval = None
    decision = judge(proof, approval, at, 2 if action == "rollback" else 1)
    if action != "rollback" and (decision.status != "pass" or proof.bundle != body.bundle):
        raise HTTPException(409, "승인 조건이 충족되지 않았습니다. 검증 내역을 확인하세요.")
    event = Event(
        action=action,
        at=at,
        bundle=body.bundle,
        approval=approval,
        decision=decision,
        previous=digest([key, len(events), encode(latest)]),
        reason=body.reason if isinstance(body, Rollback) else None,
    )
    append(conn, key, len(events) + 1, event)
    return view(key, (*events, event), proof, at)


def routes(database: Engine) -> APIRouter:
    router = APIRouter(prefix="/v1/releases", tags=["sandbox releases"])

    @router.post("", status_code=201)
    def create(body: Start) -> Release:
        with database.begin() as conn:
            return verify(conn, body)

    @router.get("/{key}")
    def read(key: Key) -> Release:
        with database.connect() as conn:
            events = history(conn, key)
            proof = collect(conn, events[0].evidence, events[0].review_id)
            return view(key, events, proof, now())

    @router.post("/{key}/approve")
    def approve(key: Key, body: Review) -> Release:
        with database.begin() as conn:
            return transition(conn, key, "approve", body)

    @router.post("/{key}/canary")
    def promote(key: Key, body: Target) -> Release:
        with database.begin() as conn:
            return transition(conn, key, "canary", body)

    @router.post("/{key}/rollback")
    def restore(key: Key, body: Rollback) -> Release:
        with database.begin() as conn:
            return transition(conn, key, "rollback", body)

    @router.post("/{key}/probe")
    def probe(key: Key, body: Probe):
        """Route a synthetic conversation to one recorded output. Never perform a write."""
        with database.connect() as conn:
            events = history(conn, key)
            proof = collect(conn, events[0].evidence, events[0].review_id)
            release = view(key, events, proof, now())
            item = next((f for f in proof.findings if f.case_id == body.case_id), None)
            if item is None:
                raise HTTPException(404, "사례를 찾을 수 없습니다.")
            record = replay.read(conn, item.replay_id)
            if record is None:
                raise HTTPException(409, "실행 기록이 없습니다.")
            bucket = int(digest([store.PROJECT, body.conversation]), 16) % 100
            arm = (
                record.record.after if bucket < release.candidate_percent else record.record.before
            )
            return {
                "version": arm.trace.version,
                "response": arm.trace.response,
                "replay_id": item.replay_id,
            }

    return router
