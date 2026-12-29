"""Run bidirectional probes against a private in-process API with an ephemeral database."""

import json
from dataclasses import dataclass
from secrets import token_hex
from tempfile import TemporaryDirectory
from typing import Literal

from fastapi.testclient import TestClient
from httpx2 import HTTPError
from sqlalchemy import select

from rule_replay import db, store
from rule_replay.audit.isolation import assess
from rule_replay.audit.isolation_inputs import PLAN, Assessment, Probe
from rule_replay.experiments.report import recorded_report


@dataclass(frozen=True)
class Report:
    rows: tuple[Probe, ...]
    assessment: Assessment
    version: Literal["project-isolation-v1"] = "project-isolation-v1"
    release_evidence: Literal[False] = False


def snapshot(engine):
    # Include both projects, not just the principal's rows. Compare the full state, not row counts.
    with engine.connect() as conn:
        return tuple(
            conn.execute(select(t).order_by(*t.primary_key.columns)).all()
            for t in db.metadata.sorted_tables
        )


def setup(client, auth, resource):
    def create(path, body):
        r = client.post("/v1/" + path, headers=auth, json=body)
        r.raise_for_status()
        return r.json()

    if resource == "prompt":
        prompt = create("artifacts", {"template": "{policy}\n문의 {question}\n기한 {limit}"})
        key = prompt["id"]
        return "/v1/artifacts/" + key, "PUT", "/v1/aliases/demo", {"prompt_id": key, "revision": 0}
    if resource == "review":
        sheet = create("reviews", None)
        path = "/v1/reviews/" + sheet["id"] + "/seats/a"
        return (
            path,
            "POST",
            path + "/T01",
            {
                "target": sheet["target"],
                "old": "거절",
                "new": "검토",
                "clause": "standard",
                "note": "경과 조항을 확인해야 합니다.",
            },
        )
    if resource == "release":
        release = create("releases", {"case_id": "R10"})
        path = "/v1/releases/" + release["id"]
        return (
            path,
            "POST",
            path + "/approve",
            {
                "revision": release["revision"],
                "bundle": release["history"][0]["bundle"],
                "transition": "manual_review",
            },
        )
    if resource != "experiment":
        raise ValueError("Unknown resource")
    item = create(
        "experiments",
        {
            "mode": "recorded",
            "pair": "BE",
            "capture": recorded_report().capture.digest,
            "cap_microusd": 396000,
        },
    )
    path = item["status_url"]
    return path, "POST", path + "/cancel", None


def collect() -> tuple[Probe, ...]:
    from rule_replay.api import create_app

    keys = {name: {"owner": token_hex(32)} for name in ("alpha", "beta")}

    def auth(name):
        return {
            "X-Project": name,
            "Authorization": "Bearer " + keys[name]["owner"],
            "Idempotency-Key": "same-request",
        }

    with TemporaryDirectory(prefix="rr-isolation-") as folder:
        engine = db.make_engine(f"sqlite:///{folder}/lab.db")
        try:
            db.metadata.create_all(engine)
            with engine.begin() as conn:
                for name in keys:
                    with store.project(name):
                        store.seed(conn)

            app = create_app(
                engine,
                settings={
                    "RR_PROJECT_KEYS": json.dumps(keys),
                    "RR_WORKER_MODE": "external",
                },
            )
            rows = []
            with TestClient(app, raise_server_exceptions=False, follow_redirects=False) as client:
                for case in PLAN:
                    source, peer, resource = case
                    try:
                        path, method, write, payload = setup(client, auth(source), resource)
                    except HTTPError as exc:
                        # Never expose setup payloads or credentials in a failed run.
                        raise ValueError("Isolation fixture unavailable") from exc
                    own = client.get(path, headers=auth(source))
                    before = snapshot(engine)
                    other = client.get(path, headers=auth(peer))
                    changed = snapshot(engine) != before
                    mixed = client.get(path, headers=auth(source) | {"X-Project": peer})
                    changed |= snapshot(engine) != before
                    change = client.request(method, write, headers=auth(peer), json=payload)
                    changed |= snapshot(engine) != before
                    rows.append(
                        Probe(
                            case,
                            own.status_code,
                            other.status_code,
                            mixed.status_code,
                            change.status_code,
                            changed,
                        )
                    )
            return tuple(rows)
        finally:
            engine.dispose()


def run() -> Report:
    rows = collect()
    return Report(rows, assess(rows))
