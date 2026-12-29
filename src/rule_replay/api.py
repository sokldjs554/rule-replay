import os
import sqlite3
from collections.abc import Mapping
from contextlib import asynccontextmanager
from threading import BoundedSemaphore
from time import monotonic
from typing import Annotated
from uuid import uuid4

from fastapi import Depends, FastAPI, HTTPException, Path, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from sqlalchemy import Engine, exc, select

from rule_replay import db, operations, projects, store
from rule_replay.audit import (
    causes,
    claim_recovery,
    claims,
    isolation_trial,
    reliability,
    resolutions,
    verdicts,
)
from rule_replay.audit import report as audit
from rule_replay.audit.review import Finding as ErrorFinding
from rule_replay.checks.answer import AnswerReport, GroundingRequest, check_answer
from rule_replay.checks.outcomes import ResolutionReport, ResolutionRequest, check_goals
from rule_replay.compare import consent, replay, travel
from rule_replay.compare.sandbox import SimulationRequest, UnsupportedSimulation
from rule_replay.experiments import (
    ablation,
    api_timing,
    boundary_report,
    closure_report,
    collection_report,
    contrast_report,
    corroboration_report,
    deadline_report,
    deferred_report,
    disclosure_report,
    followup_report,
    guard_results,
    handoff_attribution_report,
    handoff_backfill_report,
    handoff_closure_report,
    handoff_containment_report,
    handoff_cutoff_report,
    handoff_finalize_report,
    handoff_promotion_report,
    handoff_report,
    handoff_snapshot_report,
    load_capture,
    load_profile,
    margins,
    policy_report,
    preflight_report,
    probe_report,
    quote,
    recheck_results,
    reconcile_report,
    recovery,
    recovery_gate_report,
    repair_report,
    repeats,
    reservation_report,
    residual_report,
    retest_report,
    retry_report,
    return_report,
    rollout,
    safeguard_report,
    sizing_report,
    switch_report,
    trace_results,
    transition,
    triage_report,
    write_audit_report,
)
from rule_replay.experiments.report import ComparisonRequest, Report, recorded_report
from rule_replay.holdout import key_demo, review_demo, score_demo, traces
from rule_replay.holdout.review_blocks import Vote
from rule_replay.models import AnalyzeRequest, Comparison, Workspace
from rule_replay.policy.analysis import compare
from rule_replay.policy.document import parse
from rule_replay.registry.api import permission
from rule_replay.registry.api import routes as registry_routes
from rule_replay.release import alerts
from rule_replay.release.service import routes as release_routes
from rule_replay.reviews.rounds import routes as review_routes


def create_app(
    engine: Engine | None = None, *, settings: Mapping[str, str] = os.environ
) -> FastAPI:
    credentials = projects.keyring(settings)
    database = engine if engine is not None else db.make_engine()

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        yield
        if engine is None:
            database.dispose()

    def verify_project(request: Request):
        if request.url.path == "/healthz":
            return
        # Never reopen a protected default workspace if the server loses its keyring.
        with database.connect() as conn:
            required = conn.scalar(
                select(db.projects.c.require_auth).where(db.projects.c.id == projects.current())
            )
        if required is None or required != (request.state.project_role is not None):
            raise HTTPException(403, "프로젝트 접근 설정과 초기화 상태를 확인하세요.")

    api = FastAPI(
        title="Rule Replay",
        version="0.1.0",
        lifespan=lifespan,
        dependencies=[Depends(verify_project)],
    )

    api.include_router(release_routes(database, alerts.enabled(settings)))
    api.include_router(review_routes(database))
    api.include_router(registry_routes(database, settings))

    meter = operations.Meter()

    @api.get("/v1/operations", dependencies=[permission("read", settings)])
    def read_operations() -> operations.Snapshot:
        with database.connect() as conn:
            return meter.read(conn)

    @api.get("/v1/alerts")
    def recent_alerts() -> list[alerts.Alert]:
        with database.connect() as conn:
            return alerts.recent(conn)

    @api.middleware("http")
    async def request_id(request: Request, call_next):
        identifier = uuid4().hex
        # All data routes, including downloads and background work, share one scope.
        if request.url.path in (
            "/healthz",
            "/docs",
            "/docs/oauth2-redirect",
            "/redoc",
            "/openapi.json",
        ):
            response = await call_next(request)
        else:
            try:
                name, role = projects.authenticate(request, credentials)
            except HTTPException as error:
                response = JSONResponse({"detail": error.detail}, status_code=403)
            else:
                request.state.project_role = role
                with projects.project(name):
                    started = monotonic()
                    status = 500
                    try:
                        response = await call_next(request)
                        status = response.status_code
                    finally:
                        route = getattr(request.scope.get("route"), "path", None)
                        if (
                            route
                            and route not in ("/v1/operations", "/v1/alerts")
                            and status != 403
                        ):
                            meter.record(f"{request.method} {route}", identifier, status, started)
                response.headers["X-Project"] = name
                if role is not None:
                    response.headers["X-Project-Role"] = role
            response.headers["Cache-Control"] = "no-store"
        response.headers["X-Request-Id"] = identifier
        return response

    @api.exception_handler(RequestValidationError)
    async def invalid(_request: Request, _err: RequestValidationError):
        if _request.url.path.split("/")[2] in (
            "artifacts",
            "registry",
            "aliases",
            "datasets",
            "traces",
            "integrations",
            "evaluations",
        ):
            return JSONResponse(
                status_code=422, content={"detail": "변수, 합성 입력 형식과 요청 키를 확인하세요."}
            )
        if _request.url.path.startswith("/v1/reviews"):
            return JSONResponse(
                status_code=422,
                content={
                    "detail": "검토 역할과 근거를 확인하세요. 의견은 개인정보 없이 한글로 작성해 주세요."
                },
            )
        if _request.url.path == "/v1/checks/error-review":
            return JSONResponse(
                status_code=422, content={"detail": "검토 결과와 교체 실험 값을 확인하세요."}
            )
        if _request.url.path.startswith("/v1/releases"):
            return JSONResponse(
                status_code=422, content={"detail": "대상 버전과 검토 조건을 확인하세요."}
            )
        if _request.url.path == "/v1/experiments/transition":
            return JSONResponse(
                status_code=422,
                content={"detail": "구매일, 신청일과 기존 주문 적용 조건을 확인하세요."},
            )
        if _request.url.path == "/v1/experiments/trace-collection":
            return JSONResponse(
                status_code=422,
                content={
                    "detail": "정상·위험 최소 수량, 위험 비율 범위, 목표 확률과 예산을 확인하세요."
                },
            )
        if _request.url.path == "/v1/experiments/trace-sizing":
            return JSONResponse(
                status_code=422,
                content={"detail": "세 건수를 각각 0부터 10,000까지의 정수로 입력하세요."},
            )
        if _request.url.path.startswith("/v1/experiments/"):
            return JSONResponse(
                status_code=422, content={"detail": "비교 설정과 실행 기록을 확인하세요."}
            )
        if _request.url.path == "/v1/checks/grounding":
            return JSONResponse(
                status_code=422, content={"detail": "답변, 근거 ID와 시각을 확인하세요."}
            )
        if _request.url.path == "/v1/checks/resolution":
            return JSONResponse(
                status_code=422, content={"detail": "목표와 증거의 종류 및 순서를 확인하세요."}
            )
        detail = (
            "실행 ID, 평가 사례와 실행 조건을 확인하세요."
            if _request.url.path.startswith("/v1/state-replays")
            else "정책 본문, 버전 ID, 시행일을 확인하세요."
        )
        return JSONResponse(status_code=422, content={"detail": detail})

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
            for name in credentials or (projects.DEFAULT,):
                with projects.project(name):
                    if conn.scalar(
                        select(db.projects.c.require_auth).where(db.projects.c.id == name)
                    ) != (credentials is not None):
                        raise ValueError("Project configuration mismatch")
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

    @api.post("/v1/checks/error-review")
    def review_error(body: audit.Input) -> ErrorFinding:
        """Classify supplied evidence without storage or external calls."""
        return audit.check(body)

    @api.get("/v1/audits/reliability")
    def grader_reliability() -> reliability.Report:
        """Rescore pinned records locally. Does not write replays or authorize releases."""
        return reliability.run()

    @api.get("/v1/audits/reliability.json", response_class=Response)
    def grader_download() -> Response:
        return Response(
            reliability.run().model_dump_json(indent=2),
            media_type="application/json",
            headers={"Content-Disposition": 'attachment; filename="rule-replay-reliability.json"'},
        )

    isolation_slots = BoundedSemaphore(2)

    @api.post("/v1/audits/isolation", dependencies=[projects.require("owner")])
    def audit_isolation() -> isolation_trial.Report:
        """Only the two disposable fixtures are probed. No client-selected targets."""
        if not isolation_slots.acquire(blocking=False):
            raise HTTPException(429, "격리 검증이 실행 중입니다. 잠시 후 다시 시도하세요.")
        try:
            return isolation_trial.run()
        finally:
            isolation_slots.release()

    @api.post("/v1/audits/causes")
    def audit_causes() -> causes.Report:
        """Compare controlled component replacements without disclosing injection labels."""
        with database.connect() as conn:
            return causes.run(conn)

    @api.post("/v1/audits/causes/{trial_id}/followup")
    def followup_causes(trial_id: str, body: causes.FollowupRequest) -> causes.Followup:
        if body.suite_digest != causes.suite_digest():
            raise HTTPException(409, "사례집이 변경됐습니다. 최초 분석을 다시 실행하세요.")
        with database.connect() as conn:
            try:
                return causes.followup(conn, trial_id)
            except causes.TrialNotFound as exc:
                raise HTTPException(404, "실험을 찾을 수 없습니다.") from exc
            except causes.Ineligible as exc:
                raise HTTPException(422, "추가 검증 조건에 해당하지 않습니다.") from exc

    @api.post("/v1/audits/resolutions", dependencies=[projects.require("evaluate")])
    def audit_resolutions() -> resolutions.Report:
        """Compare message, tool and verified ticket outcomes on the same recorded evidence."""
        with database.begin() as conn:
            return resolutions.run(conn)

    @api.post("/v1/audits/claims", dependencies=[projects.require("evaluate")])
    def audit_claims() -> claim_recovery.AuditReport:
        """Compare three baselines and recheck ambiguous statements on the same evidence."""
        with database.begin() as conn:
            return claim_recovery.with_recovery(claims.run(conn))

    @api.post("/v1/audits/verdicts", dependencies=[projects.require("evaluate")])
    def audit_verdicts() -> verdicts.Report:
        """Regrade recorded return evidence against old and version-specific references."""
        with database.begin() as conn:
            return verdicts.run(conn)

    @api.post("/v1/audits/returns", dependencies=[projects.require("evaluate")])
    def audit_returns() -> audit.Audit:
        """Create synthetic replays and compare evaluators on the same evidence."""
        with database.begin() as conn:
            return audit.run(conn)

    @api.get("/v1/experiments/trace-overlap")
    def trace_overlap(threshold: Annotated[int, Query(ge=1, le=100)] = 90) -> traces.Demo:
        """Show fixed public examples only. No private packet can be supplied."""
        return traces.demo(threshold)

    @api.get("/v1/experiments/trace-review")
    def trace_review(a: Vote = "different", b: Vote = "different") -> review_demo.Demo:
        """Vary the two fictional votes for A and C. No files or case IDs are accepted."""
        return review_demo.demo(a, b)

    @api.get("/v1/experiments/trace-key")
    def trace_answer_key(resolve: bool = False) -> key_demo.Demo:
        """Compare fixed fictional ballots. Never load or update private reviews."""
        return key_demo.demo(resolve)

    @api.get("/v1/experiments/trace-comparison")
    def trace_comparison() -> trace_results.Calibration:
        """Read a recorded calibration aggregate without running a model."""
        return trace_results.recorded()

    @api.get("/v1/experiments/trace-guard")
    def trace_guard() -> guard_results.GuardReport:
        """Return the offline closure audit without accessing private claims or taking action."""
        return guard_results.recorded()

    @api.get("/v1/experiments/trace-recheck")
    def trace_recheck() -> recheck_results.RecheckReport:
        """Return paired calibration counts without loading individual consent histories."""
        return recheck_results.recorded()

    @api.get("/v1/experiments/trace-bounds")
    def trace_bounds() -> closure_report.ClosureReport:
        """Compute simultaneous bounds for each public calibration group separately."""
        return closure_report.recorded()

    @api.post("/v1/experiments/trace-sizing")
    def trace_sizing(data: sizing_report.SizingRequest) -> sizing_report.SizingReport:
        """Compute a hypothetical minimum composition, independent of calibration cases."""
        return sizing_report.calculate(data)

    @api.post("/v1/experiments/trace-collection")
    def trace_collection(
        data: collection_report.CollectionRequest,
    ) -> collection_report.CollectionReport:
        """Plan fixed-size sampling for two quotas without collecting or labeling requests."""
        return collection_report.calculate(data)

    @api.get("/v1/experiments/trace-prompts")
    def trace_prompts() -> trace_results.PromptCalibration:
        """Read aggregate v1/v2 results for the same model and calibration evidence."""
        return trace_results.recorded_prompts()

    @api.get("/v1/experiments/trace-score")
    def trace_score(
        uses: score_demo.UsePrediction = "partial",
        erasure: score_demo.DeletionPrediction = "verified",
    ) -> score_demo.Demo:
        """Only fixed public evidence. The private calibration CLI is never invoked."""
        return score_demo.demo(uses, erasure)

    @api.get("/v1/experiments/consent")
    def consent_report() -> consent.Report:
        """Synthetic consent events and erasure probes. No customer data or outbound messages."""
        return consent.report()

    @api.get("/v1/experiments/travel")
    def travel_report() -> travel.TravelReport:
        """Run isolated travel scenarios. No external calls or release evidence."""
        return travel.report()

    @api.get("/v1/experiments/policy-pairs")
    def policy_pairs() -> policy_report.PolicyReport:
        """Compare archived synthetic predictions without running inference or writing orders."""
        try:
            return policy_report.report()
        except (ValueError, OSError) as error:
            raise HTTPException(503, "저장된 모델 응답을 검증할 수 없습니다.") from error

    @api.get("/v1/experiments/policy-repairs")
    def policy_repairs() -> repair_report.RepairReport:
        """Inspect the recorded prompt experiment. No inference, release or order mutation."""
        try:
            return repair_report.report()
        except (ValueError, OSError) as error:
            raise HTTPException(503, "입력 변경 실험 기록을 검증할 수 없습니다.") from error

    @api.get("/v1/experiments/policy-safeguards")
    def policy_safeguards() -> safeguard_report.Report:
        """Replay public decisions only. No order changes or release permissions."""
        try:
            return safeguard_report.report()
        except (ValueError, OSError) as error:
            raise HTTPException(503, "정책 대조 기록을 검증할 수 없습니다.") from error

    @api.get("/v1/experiments/return-handoff-containment")
    def handoff_containment_summary() -> handoff_containment_report.Report:
        """Verify rollback attempts on disposable routes and expose only summary fields."""
        try:
            return handoff_containment_report.report()
        except (ValueError, OSError, sqlite3.Error) as error:
            raise HTTPException(503, "조건부 복구 기록을 검증할 수 없습니다.") from error

    @api.get("/v1/experiments/return-handoff-attribution")
    def handoff_attribution_summary() -> handoff_attribution_report.Report:
        """Publish the resolver's view separately from the independent SQL observations."""
        try:
            return handoff_attribution_report.report()
        except (ValueError, OSError, sqlite3.Error) as error:
            raise HTTPException(503, "전환 저장 주체를 검증할 수 없습니다.") from error

    @api.get("/v1/experiments/return-handoff-promotion")
    def handoff_promotion_summary() -> handoff_promotion_report.Report:
        """Replay a disposable canary register and return only verified aggregates."""
        try:
            return handoff_promotion_report.report()
        except (ValueError, OSError, sqlite3.Error) as error:
            raise HTTPException(503, "카나리 전환 기록을 검증할 수 없습니다.") from error

    @api.get("/v1/experiments/return-handoff-cutoff")
    def handoff_cutoff_summary() -> handoff_cutoff_report.Report:
        """Read verified logical windows and simulated release decisions."""
        try:
            return handoff_cutoff_report.report()
        except (ValueError, OSError, sqlite3.Error) as error:
            raise HTTPException(503, "심사 시각 대조 기록을 검증할 수 없습니다.") from error

    @api.get("/v1/experiments/return-handoff-snapshot")
    def handoff_snapshot_summary() -> handoff_snapshot_report.Report:
        """Replay two isolated stores and publish verified observation windows."""
        try:
            return handoff_snapshot_report.report()
        except (ValueError, OSError, sqlite3.Error) as error:
            raise HTTPException(503, "시점 대조 기록을 검증할 수 없습니다.") from error

    @api.get("/v1/experiments/return-handoff-finalize")
    def handoff_finalize_summary() -> handoff_finalize_report.Report:
        """Verify synthetic conditional closures without touching operational data."""
        try:
            return handoff_finalize_report.report()
        except (ValueError, OSError, sqlite3.Error) as error:
            raise HTTPException(503, "조건부 종결 기록을 검증할 수 없습니다.") from error

    @api.get("/v1/experiments/return-handoff-backfill")
    def handoff_backfill_summary() -> handoff_backfill_report.Report:
        """Read aggregate synthetic recovery outcomes without exposing individual tickets."""
        try:
            return handoff_backfill_report.report()
        except (ValueError, OSError, sqlite3.Error) as error:
            raise HTTPException(503, "누락 보고 복원 기록을 검증할 수 없습니다.") from error

    @api.get("/v1/experiments/return-handoff-closure")
    def handoff_closure_summary() -> handoff_closure_report.Report:
        """Compare synthetic handoff histories with independent ledger evidence."""
        try:
            return handoff_closure_report.report()
        except (ValueError, OSError, sqlite3.Error) as error:
            raise HTTPException(503, "이관 종결 기록을 검증할 수 없습니다.") from error

    @api.get("/v1/experiments/return-disclosure")
    def disclosure_summary() -> disclosure_report.Report:
        """Inspect synthetic handoff observations without returning any ticket values."""
        try:
            return disclosure_report.report()
        except (ValueError, OSError, sqlite3.Error) as error:
            raise HTTPException(503, "이관 정보 노출 검사 기록을 검증할 수 없습니다.") from error

    @api.get("/v1/experiments/return-write-audit")
    def write_audit_summary() -> write_audit_report.Report:
        """Replay synthetic committed changes without modifying the application ledger."""
        try:
            return write_audit_report.report()
        except (ValueError, OSError) as error:
            raise HTTPException(503, "원장 변경 감사 기록을 검증할 수 없습니다.") from error

    @api.get("/v1/experiments/return-recovery-gate")
    def recovery_gate_summary() -> recovery_gate_report.Report:
        """Replay a synthetic release review without creating an approval or deployment."""
        try:
            return recovery_gate_report.report()
        except (ValueError, OSError) as error:
            raise HTTPException(503, "복구 심사 기록을 검증할 수 없습니다.") from error

    @api.get("/v1/experiments/return-handoff")
    def handoff_summary() -> handoff_report.Report:
        """Check reports against a synthetic ledger without contacting reviewers."""
        try:
            return handoff_report.report()
        except (ValueError, OSError) as error:
            raise HTTPException(503, "이관 검증 기록을 확인할 수 없습니다.") from error

    @api.get("/v1/experiments/return-triage")
    def triage_summary() -> triage_report.Report:
        """Replay synthetic reviews without claiming or reading real orders."""
        try:
            return triage_report.report()
        except (ValueError, OSError) as error:
            raise HTTPException(503, "접수 이관 기록을 검증할 수 없습니다.") from error

    @api.get("/v1/experiments/return-deferred")
    def deferred_summary() -> deferred_report.Report:
        """Return verified synthetic follow-up results without touching the configured ledger."""
        try:
            return deferred_report.report()
        except (ValueError, OSError) as error:
            raise HTTPException(503, "접수 재확인 기록을 검증할 수 없습니다.") from error

    @api.get("/v1/experiments/return-reconcile")
    def reconcile_summary() -> reconcile_report.Report:
        """Only replay synthetic inputs. No live database access or recovery actions."""
        try:
            return reconcile_report.report()
        except (ValueError, OSError) as error:
            raise HTTPException(503, "접수 복구 기록을 검증할 수 없습니다.") from error

    @api.get("/v1/experiments/return-reservation")
    def reservation_summary() -> reservation_report.Report:
        """Expose only a fixed replay in a temporary isolated ledger."""
        try:
            return reservation_report.report()
        except (ValueError, OSError, sqlite3.Error) as error:
            raise HTTPException(503, "접수 기록을 검증할 수 없습니다.") from error

    @api.get("/v1/experiments/ledger-preflight")
    def preflight_summary() -> preflight_report.Report:
        """Replay both frozen model runs against the isolated ledger."""
        try:
            return preflight_report.report()
        except (ValueError, OSError, sqlite3.Error) as error:
            raise HTTPException(503, "원장 확인 기록을 검증할 수 없습니다.") from error

    @api.get("/v1/experiments/model-switch")
    def switch_summary() -> switch_report.Report:
        """Compare observed responses on the same v8 requests without new calls."""
        try:
            return switch_report.report()
        except (ValueError, OSError) as error:
            raise HTTPException(503, "모델 교체 비교 기록을 확인할 수 없습니다.") from error

    @api.get("/v1/experiments/return-boundary")
    def boundary_summary() -> boundary_report.Report:
        """Replay the frozen public pairs without inference or order changes."""
        try:
            return boundary_report.report()
        except (ValueError, OSError) as error:
            raise HTTPException(503, "경계 검증 기록을 확인할 수 없습니다.") from error

    @api.get("/v1/experiments/return-retest")
    def retest_summary() -> retest_report.Report:
        """Only a verified aggregate is served. No inference or order changes."""
        try:
            return retest_report.report()
        except (ValueError, OSError) as error:
            raise HTTPException(503, "독립 재평가 기록을 검증할 수 없습니다.") from error

    @api.get("/v1/experiments/return-corroboration")
    def corroboration_summary() -> corroboration_report.Report:
        """Read only the locked replay. The endpoint cannot apply a proposal."""
        try:
            return corroboration_report.report()
        except (ValueError, OSError) as error:
            raise HTTPException(503, "근거 대조 기록을 검증할 수 없습니다.") from error

    @api.get("/v1/experiments/return-residual")
    def residual_summary() -> residual_report.Report:
        """Serve observations and what-if audits without changing order outcomes."""
        try:
            return residual_report.report()
        except (ValueError, OSError) as error:
            raise HTTPException(503, "잔여 실패 기록을 검증할 수 없습니다.") from error

    @api.get("/v1/experiments/return-retry")
    def retry_summary() -> retry_report.Summary:
        """Read only the offline aggregate. No live model calls or order updates."""
        try:
            return retry_report.report()
        except (ValueError, OSError) as error:
            raise HTTPException(503, "재질의 기록을 검증할 수 없습니다.") from error

    @api.get("/v1/experiments/return-deadline")
    def deadline_summary() -> deadline_report.Summary:
        """Serve the frozen comparison without changing eligibility or release state."""
        try:
            return deadline_report.report()
        except (ValueError, OSError) as error:
            raise HTTPException(503, "기한 비교 기록을 검증할 수 없습니다.") from error

    @api.get("/v1/experiments/return-probe")
    def return_probe_summary() -> probe_report.Summary:
        """Serve counts only. The original decisions remain in force."""
        try:
            return probe_report.report()
        except (ValueError, OSError) as error:
            raise HTTPException(503, "질문 제거 실험 기록을 검증할 수 없습니다.") from error

    @api.get("/v1/experiments/return-holdout")
    def return_holdout() -> return_report.Summary:
        """Read the fixed aggregate without touching private evidence or running a model."""
        try:
            return return_report.report()
        except (ValueError, OSError) as error:
            raise HTTPException(503, "독립 평가 기록을 검증할 수 없습니다.") from error

    @api.get("/v1/experiments/returns")
    def benchmark() -> Report:
        """Recompute all four paired comparisons from measured local CPU records."""
        return recorded_report()

    @api.get("/v1/experiments/rollout")
    def rollout_report() -> rollout.Report:
        """Compare recorded transitions and served versions. Never authorize a release."""
        return rollout.report()

    @api.get("/v1/experiments/rollout-followup")
    def canary_followup(
        selection: Annotated[followup_report.Selection, Query()],
    ) -> followup_report.Report:
        """Simulate a bounded continuation of the first 5% checkpoint without changing releases."""
        try:
            return followup_report.report(selection)
        except (ValueError, KeyError) as exc:
            raise HTTPException(503, "기준 관측 기록을 확인할 수 없습니다.") from exc

    @api.get("/v1/experiments/rollout-contrast")
    def canary_contrast() -> contrast_report.Report:
        """Read matched sandbox forks and recovery probes without changing any release."""
        return contrast_report.report()

    @api.get("/v1/experiments/rollout.json", response_class=Response)
    def rollout_download() -> Response:
        return Response(
            rollout.report().capture.model_dump_json(indent=2),
            media_type="application/json",
            headers={"Content-Disposition": 'attachment; filename="rule-replay-rollout.json"'},
        )

    @api.get("/v1/experiments/recovery")
    def recovery_report() -> recovery.Report:
        """Inspect the recorded experiment without starting jobs or injecting faults."""
        return recovery.report()

    @api.get("/v1/experiments/recovery.json", response_class=Response)
    def recovery_download() -> Response:
        return Response(
            recovery.report().capture.model_dump_json(indent=2),
            media_type="application/json",
            headers={"Content-Disposition": 'attachment; filename="rule-replay-recovery.json"'},
        )

    @api.get("/v1/experiments/load")
    def load_report() -> load_profile.Report:
        """Read local concurrency results. No load is generated by this endpoint."""
        return load_profile.report()

    @api.get("/v1/experiments/load.csv", response_class=Response)
    def load_csv() -> Response:
        return Response(
            load_capture.recorded().csv_text,
            media_type="text/csv",
            headers={"Content-Disposition": 'attachment; filename="rule-replay-load.csv"'},
        )

    @api.get("/v1/experiments/api-timing")
    def api_timing_report() -> api_timing.Report:
        """Return the recorded loopback timing distribution without issuing any requests."""
        return api_timing.report()

    @api.get("/v1/experiments/api-timing.csv", response_class=Response)
    def api_timing_csv() -> Response:
        return Response(
            api_timing.recorded().csv_text,
            media_type="text/csv",
            headers={"Content-Disposition": 'attachment; filename="rule-replay-api-timing.csv"'},
        )

    @api.get("/v1/experiments/margins")
    def score_margins() -> margins.Report:
        """Return validated B/E clause scores without calling a model."""
        return margins.recorded()

    @api.post("/v1/experiments/quote", response_model_exclude_none=True)
    def preview_cost(body: quote.Plan) -> quote.Quote:
        """Estimate the two-arm token budget without reserving funds or making calls."""
        try:
            return quote.estimate(body)
        except quote.InvalidHistory as exc:
            raise HTTPException(422, "작업 ID와 예약·정산 순서, 중복 금액을 확인하세요.") from exc

    @api.post("/v1/experiments/repeats")
    def repeat_preview(body: repeats.Schedule) -> repeats.Report:
        """Replay three or five isolated R10 trials with server-observed effects."""
        return repeats.run(database, body)

    @api.post("/v1/experiments/transition")
    def preview_transition(body: transition.Order) -> transition.Report:
        """Compare the original v8 simulation with a hypothetical transition on a synthetic order."""
        with database.connect() as conn:
            before, after = (store.read_document(conn, v) for v in ("v7", "v8"))
        try:
            return transition.preview(body, before, after)
        except UnsupportedSimulation as exc:
            raise HTTPException(422, "구판 시행일 이후의 일반 상품 주문을 사용하세요.") from exc

    @api.post("/v1/experiments/compare")
    def compare_records(body: ComparisonRequest) -> ablation.Comparison:
        """Compare two previously measured arms without storing data or invoking a provider."""
        try:
            return ablation.compare(
                body.baseline.to_arm(), body.candidate.to_arm(), draws=body.draws, seed=body.seed
            )
        except ValueError as exc:
            raise HTTPException(
                422, "동일한 모드와 실행 키를 사용하고 한 요인만 변경하세요."
            ) from exc

    @api.post("/v1/checks/grounding")
    def grounding(body: GroundingRequest) -> AnswerReport:
        """Check supported Korean templates against supplied evidence without saving it."""
        return check_answer(body.answer, body.evidence())

    @api.post("/v1/checks/resolution")
    def resolution(body: ResolutionRequest) -> ResolutionReport:
        """Score a single order's verified events at a logical cutoff without saving them."""
        return check_goals(body)

    @api.post("/v1/state-replays", dependencies=[projects.require("evaluate")])
    def run_state(body: SimulationRequest) -> replay.Replay:
        """Run both seeded policies in separate stores. Allow independent faults in both arms."""
        try:
            with database.begin() as conn:
                return replay.execute(conn, body)
        except UnsupportedSimulation as exc:
            raise HTTPException(
                422, "이 사례에서는 선택한 실행 조건을 사용할 수 없습니다."
            ) from exc

    @api.get("/v1/state-replays/{replay_id}")
    def read_state(replay_id: str = Path(pattern=r"^[0-9a-f]{64}$")) -> replay.Replay:
        """Recompute the state differences from saved evidence without any tool writes."""
        with database.connect() as conn:
            result = replay.read(conn, replay_id)
        if result is None:
            raise HTTPException(404, "실행 기록을 찾을 수 없습니다.")
        return result

    return api


app = create_app()
