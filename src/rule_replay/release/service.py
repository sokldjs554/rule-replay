"""Independent release drills. No operation here can mutate a production route."""

import time
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import APIRouter, HTTPException
from pydantic import Field, StrictInt
from sqlalchemy import Connection, Engine
from sqlalchemy.exc import IntegrityError

from rule_replay import db, projects, store
from rule_replay.compare import replay
from rule_replay.compare.sandbox import SimulationRequest, UnsupportedSimulation
from rule_replay.models import Contract, Key
from rule_replay.policy.document import digest
from rule_replay.release import alerts, gate, monitor
from rule_replay.release.evidence import Evidence, SamplePolicy, collect

Hash = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
Action = Literal["verify", "approve", "canary", "rollback", "observe", "advance"]
Reason = Literal["manual", "incident", "telemetry_gap"]


class Start(SimulationRequest):
    sample_policy: SamplePolicy = "standard"
    holdout_id: Hash | None = None
    review_id: Key | None = None


class Target(Contract):
    revision: Annotated[StrictInt, Field(ge=1)]
    bundle: Hash


class Observation(Target):
    mode: monitor.Mode


class Review(Target):
    transition: Literal["manual_review"]


class Rollback(Target):
    reason: Reason
    restore: Literal["v7"]


class Event(Contract):
    sample_policy: SamplePolicy | None = None
    action: Action
    holdout_id: Hash | None = None
    window: monitor.Window | None = None
    percent: int | None = None
    review_id: Key | None = None
    at: int
    bundle: Hash
    previous: Hash | None
    decision: gate.Decision
    evidence: tuple[Hash, ...] = ()
    approval: gate.Approval | None = None
    reason: Reason | None = None


class Progress(Contract):
    windows: int
    candidates: int
    ready: bool
    next_at: int
    last: monitor.Window | None
    due: bool


class Release(Contract):
    progress: Progress | None = None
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
        mode="json",
        exclude={
            k
            for k in ("review_id", "window", "percent", "holdout_id", "sample_policy")
            if getattr(event, k) is None
        },
    )


def append(conn: Connection, release_id: str, revision: int, event: Event, notify: bool):
    body = encode(event)
    try:
        conn.execute(
            db.release_events.insert().values(
                project_id=store.project_id(),
                release_id=release_id,
                revision=revision,
                body=body,
                digest=digest([release_id, revision, body]),
            )
        )
    except IntegrityError as exc:
        raise HTTPException(409, "다른 작업이 먼저 반영됐습니다. 다시 조회하세요.") from exc

    alerts.record(conn, release_id, revision, event, notify)


def view(key: str, events: tuple[Event, ...], proof: Evidence, at: int) -> Release:
    latest = events[-1]
    generation = 2 if latest.action == "rollback" else 1
    approval = latest.approval
    decision = judge(proof, approval, at, generation)
    stale = events[0].bundle != proof.bundle
    percent = latest.percent or (5 if latest.action == "canary" else 0)
    progress = None
    if percent:
        start = next(e for e in reversed(events) if e.action in ("canary", "advance"))
        elapsed = (at - start.at) // monitor.PERIOD
        windows = [e.window for e in events if e.window and e.window.percent == percent]
        valid = []
        for window in reversed(windows):
            if (
                not window.candidate
                or not window.baseline
                or (valid and window.slot != valid[-1].slot - 1)
            ):
                break
            valid.append(window)
        count = sum(w.candidate.count for w in valid)
        ready = bool(
            percent < 100
            and proof.holdout_passed
            and not stale
            and decision.status == "pass"
            and len(valid) >= monitor.MIN_WINDOWS
            and count >= monitor.MIN_CANDIDATES
            and valid[0].slot == elapsed
            and not valid[0].degraded
        )
        progress = Progress(
            due=elapsed > (windows[-1].slot if windows else 0),
            windows=len(valid),
            candidates=count,
            ready=ready,
            last=windows[-1] if windows else None,
            next_at=start.at + monitor.PERIOD * (windows[-1].slot + 1 if windows else 1),
        )
    return Release(
        progress=progress,
        id=key,
        revision=len(events),
        generation=generation,
        evidence=proof,
        history=events,
        decision=decision,
        stale=stale,
        expires_at=approval.approved_at + 86400 if approval else None,
        candidate_percent=percent if decision.status == "pass" and not stale else 0,
    )


def verify(conn: Connection, body: Start, *, notify: bool = False) -> Release:
    request = SimulationRequest(
        **body.model_dump(exclude={"review_id", "holdout_id", "sample_policy"})
    )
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
    proof = collect(conn, ids, body.review_id, body.holdout_id, body.sample_policy)
    key = uuid4().hex
    at = now()
    first = Event(
        action="verify",
        sample_policy=body.sample_policy,
        holdout_id=body.holdout_id,
        review_id=body.review_id,
        at=at,
        bundle=proof.bundle,
        previous=None,
        evidence=ids,
        decision=judge(proof, None, at, 1),
    )
    append(conn, key, 1, first, notify)
    return view(key, (first,), proof, at)


def recollect(conn: Connection, first: Event) -> Evidence:
    """Only the original verify event sets the policy. Older drills used standard checks."""
    return collect(
        conn, first.evidence, first.review_id, first.holdout_id, first.sample_policy or "standard"
    )


def transition(
    conn: Connection, key: str, action: Action, body: Target, *, notify: bool = False
) -> Release:
    events = history(conn, key)
    latest = events[-1]
    if body.revision != len(events) or body.bundle != events[0].bundle:
        raise HTTPException(409, "검토한 버전과 현재 대상이 다릅니다.")
    if latest.action == "rollback" or (latest.action in ("canary", "observe", "advance")) != (
        action in ("rollback", "observe", "advance")
    ):
        raise HTTPException(409, "현재 단계에서 수행할 수 없는 작업입니다.")
    proof = recollect(conn, events[0])
    at = now()
    approval = latest.approval
    if action == "approve":
        approval = gate.Approval(body.bundle, 1, "sandbox-reviewer", at)
    if action == "rollback":
        approval = None
    decision = judge(proof, approval, at, 2 if action == "rollback" else 1)
    if action != "rollback" and (decision.status != "pass" or proof.bundle != body.bundle):
        raise HTTPException(409, "승인 조건이 충족되지 않았습니다. 검증 내역을 확인하세요.")
    percent = 5 if action == "canary" else None
    window = None
    reason = body.reason if isinstance(body, Rollback) else None
    if action in ("advance", "observe"):
        active = view(key, events, proof, at)
        percent = active.candidate_percent
        progress = active.progress
        if not progress or not percent:
            raise HTTPException(409, "활성화된 후보가 없습니다.")
        if action == "advance":
            if not progress.ready:
                raise HTTPException(409, "잠금 평가와 연속 관측 조건을 확인하세요.")
            percent = {5: 25, 25: 100}[percent]
        else:
            if not isinstance(body, Observation):
                raise HTTPException(422, "관측 조건을 지정하세요.")
            start = next(e for e in reversed(events) if e.action in ("canary", "advance"))
            if at < progress.next_at and body.mode != "critical":
                raise HTTPException(409, "다음 5분 구간까지 기다려 주세요.")
            slot = (at - start.at) // monitor.PERIOD
            baseline = next(
                (
                    e.window.baseline
                    for e in reversed(events)
                    if e.window and e.window.percent == 25 and e.window.baseline
                ),
                None,
            )
            window = monitor.sample(conn, key, proof, percent, body.mode, slot, baseline)
            last = progress.last
            if window.critical or (
                last and last.slot == slot - 1 and last.degraded and window.degraded
            ):
                action, reason, approval, percent = "rollback", "incident", None, None
                decision = judge(proof, None, at, 2)
    event = Event(
        percent=percent,
        window=window,
        action=action,
        at=at,
        bundle=body.bundle,
        approval=approval,
        decision=decision,
        previous=digest([key, len(events), encode(latest)]),
        reason=reason,
    )
    append(conn, key, len(events) + 1, event, notify)
    return view(key, (*events, event), proof, at)


def routes(database: Engine, destinations: frozenset[str]) -> APIRouter:
    router = APIRouter(prefix="/v1/releases", tags=["sandbox releases"])

    def notify():
        return store.project_id() in destinations

    @router.post("", status_code=201, dependencies=[projects.require("evaluate")])
    def create(body: Start) -> Release:
        with database.begin() as conn:
            return verify(conn, body, notify=notify())

    @router.get("/{key}")
    def read(key: Key) -> Release:
        with database.connect() as conn:
            events = history(conn, key)
            proof = recollect(conn, events[0])
            return view(key, events, proof, now())

    @router.post("/{key}/approve", dependencies=[projects.require("approve")])
    def approve(key: Key, body: Review) -> Release:
        with database.begin() as conn:
            return transition(conn, key, "approve", body, notify=notify())

    @router.post("/{key}/canary", dependencies=[projects.require("approve")])
    def promote(key: Key, body: Target) -> Release:
        with database.begin() as conn:
            return transition(conn, key, "canary", body, notify=notify())

    @router.post("/{key}/observe", dependencies=[projects.require("evaluate")])
    def observe(key: Key, body: Observation) -> Release:
        with database.begin() as conn:
            return transition(conn, key, "observe", body, notify=notify())

    @router.post("/{key}/advance", dependencies=[projects.require("approve")])
    def advance(key: Key, body: Target) -> Release:
        with database.begin() as conn:
            return transition(conn, key, "advance", body, notify=notify())

    @router.post("/{key}/rollback", dependencies=[projects.require("approve")])
    def restore(key: Key, body: Rollback) -> Release:
        with database.begin() as conn:
            return transition(conn, key, "rollback", body, notify=notify())

    @router.post("/{key}/probe", dependencies=[projects.require("evaluate")])
    def probe(key: Key, body: Probe):
        """Route a synthetic conversation to one recorded output. Never perform a write."""
        with database.connect() as conn:
            events = history(conn, key)
            proof = recollect(conn, events[0])
            release = view(key, events, proof, now())
            item = next((f for f in proof.findings if f.case_id == body.case_id), None)
            if item is None:
                raise HTTPException(404, "사례를 찾을 수 없습니다.")
            record = replay.read(conn, item.replay_id)
            if record is None:
                raise HTTPException(409, "실행 기록이 없습니다.")
            _, response = monitor.serve(
                body.conversation,
                release.candidate_percent,
                (record.record.before, record.record.after),
                item.replay_id,
            )
            return response

    return router
