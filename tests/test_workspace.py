import os

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from rule_replay import db, store
from rule_replay.api import create_app


def test_workspace(client):
    assert client.get("/healthz").json() == {"status": "ready"}
    body = client.get("/v1/workspace").json()
    assert len(body["cases"]) == 12
    assert body["oracle"]["status"] == "draft"
    by_id = {v["case_id"]: (v["old"], v["new"]) for v in body["oracle"]["labels"]}
    assert by_id["R10"] == ("거절", "승인")
    assert by_id["R15"] == by_id["F72"] == ("거절", "거절")
    assert by_id["R05"] == ("승인", "승인")
    assert by_id["T01"] == ("거절", "검토")
    assert "S01" not in by_id


def test_custom_preview_cannot_inherit_or_modify_gold(client):
    original = client.get("/v1/workspace").json()
    body = {k: original["comparison"][k]["policy"].copy() for k in ("before", "after")}
    body["after"]["text"] = body["after"]["text"].replace("14일", "12일")
    res = client.post("/v1/policy-diffs", json=body)
    assert res.status_code == 200
    assert res.json()["changes"][0]["after"]["limit"] == 12
    assert "oracle" not in res.json()
    assert client.get("/v1/workspace").json() == original


def test_golden_labels_not_required_for_diff(engine, client):
    original = client.get("/v1/workspace").json()["comparison"]
    with engine.begin() as conn:
        conn.execute(db.expectations.delete())
    raw = {k: original[k]["policy"] for k in ("before", "after")}
    assert client.post("/v1/policy-diffs", json=raw).json() == original
    assert client.get("/v1/workspace").status_code == 503


def test_invalid_input_not_echoed(client):
    r = client.post("/v1/policy-diffs", json={"other": "PRIVATE_INPUT"})
    assert r.status_code == 422 and "PRIVATE_INPUT" not in r.text


def test_duplicate_version_id(client):
    doc = client.get("/v1/workspace").json()["comparison"]["before"]["policy"]
    assert (
        client.post(
            "/v1/policy-diffs", json={"before": doc, "after": {**doc, "text": "x"}}
        ).status_code
        == 422
    )


def test_seed_repeat_and_fk(engine):
    with engine.begin() as conn:
        assert store.seed(conn) == "unchanged"
        assert conn.scalar(select(func.count()).select_from(db.cases)) == 12
        with pytest.raises(IntegrityError):
            conn.execute(db.cases.delete())


@pytest.mark.parametrize(
    ("table", "updates"),
    [
        (db.policies, {"body": "corrupted"}),
        (db.clauses, {"terms": {}}),
        (db.datasets, {"digest": "0" * 64}),
        (db.oracles, {"dataset_digest": "0" * 64}),
    ],
)
def test_mismatch_fails_closed(engine, client, table, updates):
    with engine.begin() as conn:
        conn.execute(table.update().values(**updates))
    assert client.get("/healthz").status_code == 503
    assert client.get("/v1/workspace").status_code == 503


def test_seed_rollback(tmp_path):
    engine = db.make_engine(f"sqlite:///{tmp_path}/new.db")
    db.metadata.create_all(engine)
    with pytest.raises(RuntimeError), engine.begin() as conn:
        store.seed(conn)
        raise RuntimeError("stop")
    with engine.connect() as conn:
        assert conn.scalar(select(func.count()).select_from(db.projects)) == 0


@pytest.mark.skipif(not os.getenv("DATABASE_URL"), reason="requires migrated, seeded database")
def test_configured_database_readonly():
    with TestClient(create_app()) as client:
        assert client.get("/healthz").status_code == 200
        assert len(client.get("/v1/workspace").json()["oracle"]["labels"]) == 11


def test_window_details_in_workspace_and_preview(client):
    original = client.get("/v1/workspace").json()["comparison"]
    assert original["changes"][0]["window_change"] == {"kind": "expand", "first": 8, "last": 14}
    assert original["changes"][1]["window_change"]["kind"] == "same"
    pair = {k: original[k]["policy"].copy() for k in ("before", "after")}
    pair["after"]["text"] = pair["after"]["text"].replace("14일", "4일")
    preview = client.post("/v1/policy-diffs", json=pair).json()
    assert preview["changes"][0]["window_change"] == {"kind": "shrink", "first": 5, "last": 7}
    assert "oracle" not in preview


def test_quick_selection_recomputed_for_preview(client):
    original = client.get("/v1/workspace").json()["comparison"]
    assert original["selection"] == {
        "direct": ["R10", "R08", "R14"],
        "boundary": ["R15", "R07"],
        "guard": ["F72", "F48", "F49"],
        "review": ["T01"],
    }
    assert original["selection_note"] is None
    body = {k: original[k]["policy"].copy() for k in ("before", "after")}
    body["after"]["text"] = body["after"]["text"].replace("14일", "9일")
    preview = client.post("/v1/policy-diffs", json=body).json()
    assert preview["selection"] == {
        **original["selection"],
        "direct": ["R08"],
        "boundary": ["R10", "R07"],
    }
    assert preview["impacts"] == original["impacts"]
    assert client.get("/v1/workspace").json()["comparison"] == original
