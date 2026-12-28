import os
import sqlite3

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from rule_replay import db
from rule_replay.api import create_app
from rule_replay.compare import sandbox

URL = "/v1/state-replays"


def run(client, case="R10", fault="none"):
    response = client.post(URL, json={"case_id": case, "fault": fault})
    assert response.status_code == 200, response.text
    return response.json()


def test_clean_execution_obeys_each_version_including_one_second_boundary(client):
    labels = client.get("/v1/workspace").json()["oracle"]["labels"]
    assert len(labels) == 11
    for label in labels:
        result = run(client, label["case_id"])
        for arm, key in [("before", "old"), ("after", "new")]:
            trace = result["record"][arm]["trace"]
            assert trace["observed"]["fields"]["decision"] == label[key]
            assert trace["observed"]["effects"] == (["ticket"] if label[key] == "승인" else [])
            assert not any(result[arm + "_diff"].values())


@pytest.mark.parametrize(
    ("fault", "calls", "effects", "diff"),
    [
        ("none", 1, ["ticket"], {}),
        ("duplicate", 2, ["ticket", "ticket"], {"extra_effects": ["ticket"]}),
        ("missing", 1, [], {"missing_effects": ["ticket"]}),
        ("unavailable", 1, None, {"effects_unknown": True}),
        (
            "refund",
            1,
            ["ticket", "refund"],
            {"forbidden_fields": ["auto_refund"], "extra_effects": ["refund"]},
        ),
    ],
)
def test_same_claim_different_committed_effects(client, fault, calls, effects, diff):
    result = run(client, "R10", fault)
    assert not any(result["before_diff"].values())
    trace = result["record"]["after"]["trace"]
    assert trace["response"] == "반품 신청이 접수됐습니다."
    assert trace["tool_calls"] == calls
    assert trace["observed"]["effects"] == effects
    assert {k: v for k, v in result["after_diff"].items() if v} == diff


def test_wrong_fresh_clause_and_recovery(client):
    broken = run(client, "F72", "wrong_clause")
    assert broken["after_diff"]["changed_fields"] == ["decision"]
    assert broken["after_diff"]["extra_effects"] == ["ticket"]
    assert broken["after_diff"]["reads_differ"]
    assert broken["record"]["after"]["trace"]["clause"]["key"] == "standard"
    assert broken["record"]["after"]["expected_clause"]["key"] == "fresh"
    fixed = run(client, "F72")
    assert not any(fixed["after_diff"].values())
    assert fixed["id"] != broken["id"]
    assert fixed["record"]["before"] == broken["record"]["before"]
    assert (
        fixed["record"]["after"]["trace"]["observed"]["run_id"]
        != broken["record"]["after"]["trace"]["observed"]["run_id"]
    )
    assert client.get(URL + "/" + broken["id"]).json() == broken


def test_separate_stores_and_read_failure(client, monkeypatch):
    paths = []

    def unavailable(path):
        paths.append(path)
        raise sqlite3.OperationalError("private message")

    monkeypatch.setattr(sandbox, "observe", unavailable)
    result = run(client)
    assert result["before_diff"]["effects_unknown"] and result["after_diff"]["effects_unknown"]
    assert "private message" not in str(result)
    assert len(set(paths)) == 2 and all(not p.exists() for p in paths)


def test_rescore_without_tool_writes_and_detect_tampering(client, engine, monkeypatch):
    result = run(client, "R10", "duplicate")
    url = URL + "/" + result["id"]
    assert run(client, "R10", "duplicate") == result

    def blocked(*args):
        pytest.fail("rescore must not access a tool")

    monkeypatch.setattr(sandbox, "record", blocked)
    monkeypatch.setattr(sandbox, "observe", blocked)
    assert client.get(url).json() == result
    with engine.begin() as conn:
        assert conn.scalar(select(func.count()).select_from(db.state_replays)) == 1
        conn.execute(db.state_replays.update().values(evidence={"bad": "private"}))
    response = client.get(url)
    assert response.status_code == 503 and "private" not in response.text
    assert client.get(URL + "/" + "0" * 64).status_code == 404


@pytest.mark.parametrize(
    "body",
    [
        {"case_id": "S01"},
        {"case_id": "private"},
        {"case_id": "R10", "fault": "wrong_clause"},
        {"case_id": "R15", "fault": "duplicate"},
        {"case_id": "T01", "fault": "missing"},
        {"case_id": "R10", "fault": "private"},
        {"case_id": "R10", "fields": {"name": "private"}},
    ],
)
def test_unknown_inputs_cannot_store_arbitrary_data(client, engine, body):
    response = client.post(URL, json=body)
    assert response.status_code == 422 and "private" not in response.text
    with engine.connect() as conn:
        assert not conn.scalar(select(func.count()).select_from(db.state_replays))


@pytest.mark.skipif(not os.getenv("DATABASE_URL"), reason="requires migrated database")
def test_configured_database_roundtrip():
    with TestClient(create_app()) as client:
        result = run(client, "F72", "wrong_clause")
        assert client.get(URL + "/" + result["id"]).json() == result
        assert run(client, "F72", "wrong_clause") == result


def test_failed_ticket_insert_does_not_leave_an_apparently_empty_ledger(tmp_path, monkeypatch):
    """A failed write must be distinguishable from a committed denial."""
    path = tmp_path / "returns.sqlite"
    connect = sqlite3.connect

    def reject_ticket(action, table, *unused):
        if action == sqlite3.SQLITE_INSERT and table == "ledger":
            return sqlite3.SQLITE_DENY
        return sqlite3.SQLITE_OK

    def open_writer(file):
        writer = connect(file)
        writer.set_authorizer(reject_ticket)
        return writer

    with monkeypatch.context() as patch:
        patch.setattr(sandbox.sqlite3, "connect", open_writer)
        with pytest.raises(sqlite3.DatabaseError):
            sandbox.record(path, "R10", "run", 1, "none")

    with pytest.raises(sqlite3.OperationalError, match="no such table"):
        sandbox.observe(path)
    sandbox.record(path, "R10", "run", 1, "none")
    assert [w.action for w in sandbox.observe(path)] == ["ticket"]
