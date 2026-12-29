"""Collect real HTTP and SQL evidence in a disposable synthetic database."""

import argparse
import json
import os
from secrets import token_hex
from tempfile import TemporaryDirectory
from unittest.mock import patch

from fastapi.testclient import TestClient
from isolation_inputs import PLAN, Probe
from sqlalchemy import select

from rule_replay import db, store
from rule_replay.api import create_app
from rule_replay.experiments.report import recorded_report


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
            # Isolate operator configuration for this CLI's test app only.
            with patch.dict(
                os.environ,
                RR_PROJECT_KEYS=json.dumps(keys),
                RR_WORKER_MODE="external",
                RR_READ_TOKEN="",
                RR_APPROVE_TOKEN="",
                RR_EVALUATE_TOKEN="",
                RR_OWNER_TOKEN="",
                RR_REGISTRY_RPM="600",
            ):
                app = create_app(engine)
            rows = []
            with TestClient(app) as client:
                for case in PLAN:
                    source, peer, resource = case
                    path, method, write, payload = setup(client, auth(source), resource)
                    own = client.get(path, headers=auth(source))
                    before = snapshot(engine)
                    other = client.get(path, headers=auth(peer))
                    mixed = client.get(path, headers=auth(source) | {"X-Project": peer})
                    change = client.request(method, write, headers=auth(peer), json=payload)
                    rows.append(
                        Probe(
                            case,
                            own.status_code,
                            other.status_code,
                            mixed.status_code,
                            change.status_code,
                            snapshot(engine) != before,
                        )
                    )
            return tuple(rows)
        finally:
            engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--assess", action="store_true", help="직접 작성한 함수로 판정")
    args = parser.parse_args()
    rows = collect()
    for row in rows:
        print(row)
    if args.assess:
        from isolation import assess

        print(assess(rows))
