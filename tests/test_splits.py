import json
import os
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

import pytest
from fastapi import HTTPException

from rule_replay import db, store
from rule_replay.registry import splits
from rule_replay.registry.leakage import Case, find_leaks
from rule_replay.registry.storage import get, put

CHECK = "/v1/registry/splits/check"
RESERVE = "/v1/registry/splits/reserve"
A = {"id": "candidate-A", "family": "new-order", "split": "calibration", "text": "반품 ７일?!"}
B = {"id": "candidate-B", "family": "order-B", "split": "locked", "text": "반품 14일?!"}


def check(client, *cases):
    response = client.post(CHECK, json={"cases": cases})
    assert response.status_code == 200, response.text
    return response.json()


def reserve(client, report, *cases):
    return client.post(RESERVE, json={"cases": cases, "check_id": report["check_id"]})


def test_connected_groups_include_dev_and_both_splits(client):
    a = A | {"family": "R10"}
    b = B | {"text": " 반품\t7일?! "}
    report = check(client, a, b)
    assert report["counts"] == {"dev": 65, "calibration": 1, "locked": 1}
    assert report["groups"] == [["R10", a["id"], b["id"]]]
    assert not report["clear"]
    assert reserve(client, report, a, b).status_code == 409
    assert check(client, A)["revision"] == 0


@pytest.mark.parametrize("name", ["cases", "review_cases", "whys_cases"])
def test_known_text_cannot_be_relabelled(client, name):
    case = json.loads(store.data_file(name))[-1]
    report = check(client, A | {"text": "  " + case["question"].upper() + "\n"})
    assert report["groups"] == [sorted([case["id"], A["id"]])]


def test_reservation_freezes_normalized_identity_without_raw_text(client, engine):
    batch = check(client, A, B)
    assert batch["clear"] and batch == check(client, B, A)
    assert reserve(client, batch, A, B | {"text": "다른 문장"}).status_code == 409
    result = reserve(client, batch, B, A)
    assert result.status_code == 201
    with engine.connect() as conn:
        frozen = get(conn, "split", result.json()["id"])
    assert "반품" not in str(frozen) and "반품" not in str(batch)
    assert check(client, B | {"id": "C", "text": "반품 7일?!"})["groups"] == [
        ["C", A["id"], B["id"]]
    ]
    assert reserve(client, batch, A, B).status_code == 409


def test_stale_check_and_project_access(client, monkeypatch):
    report = check(client, B)
    assert reserve(client, check(client, A), A).status_code == 201
    assert reserve(client, report, B).status_code == 409
    monkeypatch.setenv("RR_EVALUATE_TOKEN", "writer")
    monkeypatch.setenv("RR_APPROVE_TOKEN", "approver")
    for path in (CHECK, RESERVE):
        assert (
            client.post(
                path, json={"cases": [A]}, headers={"Authorization": "Bearer writer"}
            ).status_code
            == 403
        )
    assert (
        client.post(
            CHECK,
            json={"cases": [B]},
            headers={"Authorization": "Bearer approver", "X-Project": "other"},
        ).status_code
        == 403
    )
    assert (
        client.post(
            CHECK, json={"cases": [B]}, headers={"Authorization": "Bearer approver"}
        ).status_code
        == 200
    )


@pytest.mark.parametrize(
    "bad", [{"split": "dev"}, {"text": " \n "}, {"answer": "private"}, {"family": ""}]
)
def test_bad_batch_is_redacted(client, bad):
    response = client.post(CHECK, json={"cases": [A | bad]})
    assert response.status_code == 422 and "private" not in response.text


def test_dev_drift_blocks_new_snapshots_and_approval(client, engine, monkeypatch):
    old = client.post("/v1/datasets", json={"cases": ["R10"]}).json()["id"]
    assert reserve(client, check(client, B), B).status_code == 201
    original = splits.desk.cases()
    monkeypatch.setattr(
        splits.desk, "cases", lambda: original + [{"id": "W26", "question": B["text"]}]
    )
    assert client.post("/v1/datasets", json={"cases": ["R05"]}).status_code == 409
    assert (
        client.post(
            f"/v1/datasets/{old}/decisions", json={"revision": 0, "action": "approve"}
        ).status_code
        == 409
    )
    assert [x["id"] for x in client.get("/v1/registry").json()["datasets"]] == [old]


def test_previous_question_stays_exposed(engine, client):
    with engine.begin() as conn:
        put(
            conn,
            "dataset",
            {"inputs": [{"id": "R10", "family": "R10", "question": "이미 노출된 질문"}]},
        )
    report = check(client, A | {"text": "이미 노출된 질문"})
    assert not report["clear"] and "R10" in report["groups"][0]


def test_concurrent_claims_roll_back_losing_manifest(engine, monkeypatch):
    sync = Barrier(2)
    inspect = splits.inspect

    def race(*args):
        report = inspect(*args)
        sync.wait(timeout=10)
        return report

    requests = []
    for case in [A, B | {"family": A["family"]}]:
        with engine.connect() as conn:
            report, _ = inspect(conn, splits.Batch(cases=[case]))
        requests.append(splits.Reservation(cases=[case], check_id=report["check_id"]))
    monkeypatch.setattr(splits, "inspect", race)

    def attempt(body):
        try:
            with engine.begin() as conn:
                splits.reserve(conn, body)
            return 201
        except HTTPException as error:
            return error.status_code

    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(attempt, requests)) == [201, 409]
    with engine.connect() as conn:
        assert len(conn.execute(store.selected(db.registry_objects, kind="split")).all()) == 1


def test_long_chain_survives_reversal():
    cases = [
        Case(f"x{i:04}", "dev" if i else "locked", str(i // 2), str((i + 1) // 2))
        for i in range(3000)
    ]
    assert find_leaks(list(reversed(cases))) == [tuple(c.id for c in cases)]


@pytest.mark.skipif(not os.getenv("DATABASE_URL"), reason="requires migrated, seeded database")
def test_configured_reservation():
    engine = db.make_engine()
    token = uuid4().hex
    candidate = A | {"id": token, "family": token, "text": token}
    try:
        # Use a rollback-only transaction so reruns never leave fake holdout cases.
        with engine.connect() as conn:
            preview, _ = splits.inspect(conn, splits.Batch(cases=[candidate]))
            splits.reserve(
                conn, splits.Reservation(cases=[candidate], check_id=preview["check_id"])
            )
            other = B | {"id": uuid4().hex, "family": token, "text": uuid4().hex}
            result, _ = splits.inspect(conn, splits.Batch(cases=[other]))
            assert tuple(sorted([token, other["id"]])) in result["groups"]
    finally:
        engine.dispose()
