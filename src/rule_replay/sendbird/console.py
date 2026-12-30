"""A single-process, loopback-only console isolated from normal project data."""

from importlib.resources import files
from secrets import compare_digest, token_hex
from threading import Lock
from typing import Literal

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import Field, StrictInt

from rule_replay import db, store
from rule_replay.compare import replay
from rule_replay.models import Contract
from rule_replay.release import service
from rule_replay.sendbird.platform import Call, DeliveryError, Room, require

ORIGIN = "http://127.0.0.1:8766"
LIMIT = 6
Fault = Literal["none", "missing", "duplicate", "unavailable", "refund"]
QUESTION = "열흘 전에 주문한 미개봉 가방을 반품하고 싶어요."
ANSWER = "반품 신청이 접수됐습니다."


class Turn(Contract):
    fault: Fault
    revision: StrictInt = Field(ge=0)


def evaluate(fault: Fault) -> dict:
    """Use the existing sandbox ledger, independent grading and release gate."""
    engine = db.make_engine("sqlite://")
    try:
        with engine.begin() as conn:
            db.metadata.create_all(conn)
            store.seed(conn)
            question = next(c.question for c in store.workspace(conn).cases if c.id == "R10")
            require(question == QUESTION)
            release = service.verify(conn, service.Start(case_id="R10", fault=fault), notify=False)
            ref = next(f for f in release.evidence.findings if f.case_id == "R10")
            run = replay.read(conn, ref.replay_id)
            require(
                run is not None
                and run.record.request.case_id == "R10"
                and run.record.request.fault == fault
            )
            trace = run.record.after.trace
            require(trace.response == ANSWER and release.scope == "sandbox")
            (claim,) = run.grounding.after.claims
            require(claim.kind == "completed")
            effects = trace.observed.effects
            return dict(
                question=question,
                answer=trace.response,
                fault=fault,
                tickets=None if effects is None else effects.count("ticket"),
                refunds=None if effects is None else effects.count("refund"),
                completion=claim.label,
                resolution=run.resolution.after.status,
                verdict=run.evaluation.verdict.kind,
                gate=release.decision.status,
            )
    finally:
        engine.dispose()


def create_console(call: Call | None, session: str) -> FastAPI:
    app = FastAPI(openapi_url=None, docs_url=None, redoc_url=None)
    room = Room(call) if call is not None else None
    lock = Lock()
    state = dict(
        mode="sendbird" if room else "offline",
        revision=0,
        limit=LIMIT,
        turn=None,
        stage="ready",
        stopped=False,
        release_evidence=False,
    )
    page = files("rule_replay.sendbird").joinpath("console.html").read_text(encoding="utf8")

    @app.middleware("http")
    async def guard(request: Request, call_next):
        origin = request.headers.get("origin")
        if (
            request.headers.get("host") != "127.0.0.1:8766"
            or (origin and origin != ORIGIN)
            or (request.method != "GET" and origin != ORIGIN)
            or (
                request.url.path != "/"
                and not compare_digest(
                    request.headers.get("x-rr-session", "").encode(), session.encode()
                )
            )
        ):
            return JSONResponse({"detail": "denied"}, status_code=403)
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Content-Security-Policy"] = (
            "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
            "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
        )
        return response

    @app.exception_handler(RequestValidationError)
    async def invalid(request, exc):
        return JSONResponse({"detail": "invalid"}, status_code=422)

    @app.get("/")
    def index():
        return HTMLResponse(page)

    @app.get("/state")
    def current():
        with lock:
            return state.copy()

    @app.post("/turn")
    def submit(body: Turn):
        if not lock.acquire(blocking=False):
            raise HTTPException(409, "busy")
        try:
            if state["stopped"] or state["revision"] != body.revision or body.revision >= LIMIT:
                raise HTTPException(409, "closed")
            state.update(revision=body.revision + 1, turn=None, stage="setup")
            key = token_hex(16)
            try:
                if room:
                    room.prepare()
                    state["stage"] = "question"
                    question_id = room.exchange(False, QUESTION, key)
                state["stage"] = "replay"
                result = evaluate(body.fault)
                if room:
                    state["stage"] = "answer"
                    answer_id = room.exchange(True, result["answer"], key)
                    require(answer_id != question_id)
                    # Preserve large IDs exactly across the JavaScript boundary.
                    result["message_ids"] = [str(question_id), str(answer_id)]
            except Exception as error:
                reason = error.args[0] if isinstance(error, DeliveryError) else "internal"
                state.update(stopped=True, reason=reason)
                return JSONResponse(state.copy(), status_code=502)
            state.update(stage="done", turn=result)
            return state.copy()
        finally:
            lock.release()

    return app
