"""Versioned artifacts, datasets and evaluation jobs within one authenticated project."""

import os
import secrets
from collections import defaultdict, deque
from collections.abc import Mapping
from math import ceil
from time import monotonic
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, Header, HTTPException, Request
from sqlalchemy import Engine

from rule_replay import store
from rule_replay.adapters import desk
from rule_replay.experiments import runs
from rule_replay.models import Contract, Key
from rule_replay.registry import catalog, jobs, splits
from rule_replay.registry.storage import Hash, append, get


def permission(scope, settings):
    def authorize(request: Request):
        role = request.state.project_role
        if role is not None:
            if scope == "read" or role in (scope, "owner"):
                return
            raise HTTPException(403, "이 작업의 권한이 없습니다.")
        tokens = {
            name: settings.get("RR_" + name.upper() + "_TOKEN")
            for name in ("read", "evaluate", "approve")
        }
        if not any(tokens.values()):
            return
        bearer = request.headers.get("Authorization", "").encode()
        for name, value in tokens.items():
            if (
                value
                and (name == scope or scope == "read")
                and secrets.compare_digest(bearer, ("Bearer " + value).encode())
            ):
                return
        raise HTTPException(403, "이 작업의 권한이 없습니다.")

    return Depends(authorize)


class Render(Contract):
    prompt: Key | Hash
    dataset_id: Hash
    case_id: Key


RequestKey = Annotated[str, Header(alias="Idempotency-Key", pattern="^[a-zA-Z0-9_-]{1,96}$")]


def routes(database: Engine, settings: Mapping[str, str] = os.environ):
    budgets = defaultdict(deque)
    mode = settings.get("RR_WORKER_MODE", "inline")
    if mode not in {"inline", "external"}:
        raise ValueError("RR_WORKER_MODE must be inline or external")
    budget = int(settings.get("RR_REGISTRY_RPM", "600"))

    async def limit():
        stamps = budgets[store.project_id()]
        now = monotonic()
        while stamps and now - stamps[0] >= 60:
            stamps.popleft()
        if len(stamps) >= max(1, budget):
            raise HTTPException(
                429,
                "요청 한도를 초과했습니다.",
                headers={"Retry-After": str(ceil(60 - (now - stamps[0])))},
            )
        stamps.append(now)

    router = APIRouter(
        prefix="/v1",
        tags=["versioned evaluation"],
        dependencies=[permission("read", settings), Depends(limit)],
    )
    write = [permission("evaluate", settings)]
    approve = [permission("approve", settings)]

    @router.get("/registry")
    def index():
        with database.connect() as conn:
            return catalog.index(conn)

    @router.post("/registry/splits/check", dependencies=approve)
    def check_splits(body: splits.Batch):
        with database.connect() as conn:
            return splits.inspect(conn, body)[0]

    @router.post("/registry/splits/reserve", status_code=201, dependencies=approve)
    def reserve_splits(body: splits.Reservation):
        with database.begin() as conn:
            return splits.reserve(conn, body)

    @router.post("/artifacts", status_code=201, dependencies=write)
    def register(body: catalog.Prompt):
        with database.begin() as conn:
            key = catalog.prompt(conn, body)
            return {"id": key, **get(conn, "prompt", key)}

    @router.get("/artifacts/{key}")
    def read_prompt(key: Hash):
        with database.connect() as conn:
            return {"id": key, **get(conn, "prompt", key)}

    @router.put("/aliases/{name}", dependencies=write)
    def move(name: Key, body: catalog.Move):
        with database.begin() as conn:
            get(conn, "prompt", body.prompt_id)
            append(conn, "alias/" + name, body.revision, body.prompt_id, "move")
            return {"name": name, "revision": body.revision + 1, "prompt_id": body.prompt_id}

    @router.post("/datasets", status_code=201, dependencies=write)
    def freeze(body: catalog.Dataset):
        with database.begin() as conn:
            key = catalog.dataset(conn, body)
            return {"id": key, **catalog.dataset_status(conn, key)}

    @router.get("/datasets/{key}")
    def read_dataset(key: Hash):
        with database.connect() as conn:
            info = catalog.dataset_status(conn, key)
            if info["status"] == "excluded":
                raise HTTPException(410, "사용 제외된 판본입니다.")
            return {"id": key, **get(conn, "dataset", key), **info}

    @router.post("/datasets/{key}/exclusions/{case_id}", dependencies=approve)
    def exclude(key: Hash, case_id: Key):
        with database.begin() as conn:
            return catalog.exclude(conn, key, case_id)

    @router.post("/datasets/{key}/decisions", dependencies=approve)
    def dataset_decision(key: Hash, body: catalog.Action):
        with database.begin() as conn:
            return catalog.decide(conn, key, body)

    @router.post("/registry/render")
    def preview(body: Render):
        with database.connect() as conn:
            return catalog.pin(conn, body.prompt, body.dataset_id, body.case_id)

    @router.get("/integrations/five-whys/cases")
    def questions():
        return desk.cases()

    @router.post("/integrations/five-whys/traces", status_code=201, dependencies=write)
    def incident(body: desk.Evidence, key: RequestKey):
        with database.begin() as conn:
            return {"id": desk.submit(conn, body, key)}

    @router.post("/traces", status_code=201, dependencies=write)
    def record(body: jobs.Trace, key: RequestKey):
        with database.begin() as conn:
            return {"id": jobs.submit(conn, body, key)}

    @router.get("/traces/{key}")
    def read_trace(key: Hash):
        with database.connect() as conn:
            obj = get(conn, "trace", key)
            if obj.get("adapter") == desk.VERSION:
                return {"id": key, "adapter": desk.VERSION, "evidence": obj["evidence"]}
            body, _, texts = jobs.trace(conn, key)
            return {"id": key, "texts": texts, **body.model_dump(mode="json")}

    @router.post("/experiments", status_code=202, dependencies=write)
    def experiment(body: runs.Request, key: RequestKey, tasks: BackgroundTasks):
        with database.begin() as conn:
            job = runs.submit(conn, body, key)
            result = runs.status(conn, job)
        if mode == "inline" and result["status"] in ("queued", "retry", "running"):
            tasks.add_task(jobs.perform_for, store.project_id(), database, job)
        return result

    @router.get("/experiments/runs")
    def recent_experiments():
        with database.connect() as conn:
            return runs.recent(conn)

    @router.get("/experiments/runs/{key}")
    def experiment_status(key: Hash):
        with database.connect() as conn:
            return runs.status(conn, key)

    @router.post("/experiments/runs/{key}/cancel", dependencies=write)
    def cancel_experiment(key: Hash):
        with database.begin() as conn:
            return runs.cancel(conn, key)

    @router.post("/evaluations", status_code=202, dependencies=write)
    def evaluate(body: jobs.Job, key: RequestKey, tasks: BackgroundTasks):
        with database.begin() as conn:
            job = jobs.enqueue(conn, body, key)
            result = jobs.status(conn, job)
        if mode == "inline" and result["status"] in ("queued", "retry", "running"):
            tasks.add_task(jobs.perform_for, store.project_id(), database, job)
        return result

    @router.get("/evaluations/{key}")
    def poll(key: Hash):
        with database.connect() as conn:
            return jobs.status(conn, key)

    @router.get("/evaluations/{key}/findings")
    def findings(key: Hash):
        with database.connect() as conn:
            status = jobs.status(conn, key)
            if status["status"] != "completed":
                raise HTTPException(409, "채점 완료 결과가 없습니다.")
            return {**status, **jobs.lookup(conn, key)}

    return router
