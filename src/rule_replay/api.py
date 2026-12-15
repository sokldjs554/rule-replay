from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy import Engine, exc

from rule_replay import db, store
from rule_replay.models import AnalyzeRequest, Comparison, Workspace
from rule_replay.policy.analysis import compare
from rule_replay.policy.document import parse


def create_app(engine: Engine | None = None) -> FastAPI:
    database = engine if engine is not None else db.make_engine()

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        yield
        if engine is None:
            database.dispose()

    api = FastAPI(title="Rule Replay", version="0.1.0", lifespan=lifespan)

    @api.exception_handler(RequestValidationError)
    async def invalid(_request: Request, _err: RequestValidationError):
        return JSONResponse(
            status_code=422, content={"detail": "정책 본문, 버전 ID, 시행일을 확인하세요."}
        )

    @api.exception_handler(exc.SQLAlchemyError)
    @api.exception_handler(ValueError)
    async def unavailable(_request: Request, _err: Exception):
        return JSONResponse(
            status_code=503,
            content={"detail": "데이터 검증 실패 · DB 초기화 및 버전을 확인하세요."},
        )

    @api.get("/healthz")
    def health() -> dict[str, str]:
        with database.connect() as conn:
            store.workspace(conn)
        return {"status": "ready"}

    @api.get("/v1/workspace")
    def review() -> Workspace:
        with database.connect() as conn:
            return store.workspace(conn)

    @api.post("/v1/policy-diffs")
    def analyze(body: AnalyzeRequest) -> Comparison:
        """Preview a pair on the demo dataset. Raw request bodies are never persisted."""
        with database.connect() as conn:
            scenarios = store.load_cases(conn)
        return compare(parse(body.before), parse(body.after), scenarios)

    return api


app = create_app()
