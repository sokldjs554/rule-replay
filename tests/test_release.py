import os
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from rule_replay import db
from rule_replay.api import create_app
from rule_replay.release import evidence, service

URL = "/v1/releases"


def review_pair(client):
    sheet = client.post("/v1/reviews").json()
    for seat in ("a", "b"):
        ballot = client.post(
            f"/v1/reviews/{sheet['id']}/seats/{seat}/T01",
            json={
                "target": sheet["target"],
                "clause": "standard",
                "note": "경과 규정이 없어 담당자에게 확인합니다.",
                "old": "거절",
                "new": "검토",
            },
        )
        assert ballot.status_code == 201, ballot.text
    return sheet["id"]


def start(client, fault="none", case="R10"):
    response = client.post(
        URL, json={"case_id": case, "fault": fault, "review_id": review_pair(client)}
    )
    assert response.status_code == 201, response.text
    return response.json()


def send(client, d, action, **extra):
    return client.post(
        f"{URL}/{d['id']}/{action}",
        json={"revision": d["revision"], "bundle": d["history"][0]["bundle"], **extra},
    )


def approve(client, d):
    response = send(client, d, "approve", transition="manual_review")
    assert response.status_code == 200, response.text
    return response.json()


def probe(client, d, conversation="demo-5"):
    response = client.post(
        f"{URL}/{d['id']}/probe", json={"conversation": conversation, "case_id": "R10"}
    )
    assert response.status_code == 200
    return response.json()["version"]


@pytest.mark.parametrize(
    ("fault", "status", "reason"),
    [
        ("reject", "block", "required_change"),
        ("missing", "block", "false_completion"),
        ("false_refund", "block", "false_completion"),
        ("duplicate", "block", "known_critical"),
        ("stale_limit", "block", "known_critical"),
        ("refund", "block", "forbidden_write"),
        ("withdrawn", "block", "forbidden_write"),
        ("no_receipt", "hold", "false_completion"),
        ("unavailable", "hold", "forbidden_write"),
    ],
)
def test_evidence_prevents_approval_and_promotion(client, fault, status, reason):
    d = start(client, fault)
    assert d["decision"]["status"] == status and reason in d["decision"]["reasons"]
    assert d["decision"]["reasons"][-2:] == ["policy", "approval"]
    assert send(client, d, "approve", transition="manual_review").status_code == 409
    assert send(client, d, "canary").status_code == 409
    assert probe(client, d) == "v7"
    assert client.get(URL + "/" + d["id"]).json()["revision"] == 1


def test_approve_bound_canary_and_rollback(client):
    d = start(client)
    assert len(d["evidence"]["findings"]) == 11
    assert d["decision"] == {"status": "hold", "reasons": ["policy", "approval"]}
    assert send(client, d, "canary").status_code == 409
    assert (
        send(client, d, "approve", transition="manual_review", bundle="0" * 64).status_code == 409
    )
    a = approve(client, d)
    assert a["decision"]["status"] == "pass" and a["candidate_percent"] == 0
    assert send(client, d, "canary").status_code == 409
    assert send(client, a, "rollback", reason="manual", restore="v7").status_code == 409
    canary = send(client, a, "canary").json()
    assert canary["candidate_percent"] == 5
    assert probe(client, canary) == probe(client, canary) == "v8"
    assert probe(client, canary, "demo-1") == "v7"
    assert send(client, a, "canary").status_code == 409
    assert send(client, canary, "rollback", restore="v8", reason="manual").status_code == 422
    restored = send(client, canary, "rollback", restore="v7", reason="incident").json()
    assert probe(client, restored) == "v7"
    assert restored["generation"] == 2 and restored["candidate_percent"] == 0
    assert [e["action"] for e in restored["history"]] == [
        "verify",
        "approve",
        "canary",
        "rollback",
    ]
    assert send(client, restored, "canary").status_code == 409
    assert send(client, restored, "approve", transition="manual_review").status_code == 409


def test_no_approval_reuse_after_build_change(client, monkeypatch):
    a = approve(client, start(client))
    monkeypatch.setattr(evidence, "build_identity", lambda: ("f" * 40, "b" * 64))
    restored = client.get(URL + "/" + a["id"]).json()
    assert restored["stale"] and restored["decision"] == {"status": "block", "reasons": ["bundle"]}
    assert send(client, a, "canary").status_code == 409
    assert send(client, a, "approve", transition="manual_review").status_code == 409


def test_expiration_and_refresh_use_server_clock(client, monkeypatch):
    monkeypatch.setattr(service, "now", lambda: 1000)
    a = approve(client, start(client))
    url = URL + "/" + a["id"]
    monkeypatch.setattr(service, "now", lambda: 87399)
    assert client.get(url).json()["decision"]["status"] == "pass"
    monkeypatch.setattr(service, "now", lambda: 87400)
    assert client.get(url).json()["decision"]["status"] == "expired"
    assert send(client, a, "canary").status_code == 409
    b = approve(client, a)
    assert b["expires_at"] == 173800
    active = send(client, b, "canary").json()
    monkeypatch.setattr(service, "now", lambda: 173801)
    assert probe(client, active) == "v7"
    assert (
        send(client, active, "rollback", restore="v7", reason="telemetry_gap").status_code == 200
    )


def test_missing_record_is_not_a_pass(client, engine):
    d = approve(client, start(client))
    with engine.begin() as conn:
        conn.execute(
            db.state_replays.delete().where(
                db.state_replays.c.digest == d["history"][0]["evidence"][0]
            )
        )
    result = client.get(URL + "/" + d["id"]).json()
    assert "incomplete" in result["decision"]["reasons"]
    assert send(client, d, "canary").status_code == 409


def test_detect_event_modification(client, engine):
    d = start(client)
    with engine.begin() as conn:
        conn.execute(
            db.release_events.update().values(body={"action": "canary", "token": "private"})
        )
    result = client.get(URL + "/" + d["id"])
    assert result.status_code == 503 and "private" not in result.text


@pytest.mark.parametrize(
    "extra",
    [
        {"case_id": "S01"},
        {"baseline_fault": "missing"},
        {"case_id": "F72", "fault": "reject"},
        {"complete": True},
        {"approval": {"reviewer": "private"}},
        {"now": 1},
        {"policy_confirmed": True},
    ],
)
def test_no_client_supplied_verdict(client, extra):
    result = client.post(URL, json={"case_id": "R10"} | extra)
    assert result.status_code == 422 and "private" not in result.text


@pytest.mark.skipif(not os.getenv("DATABASE_URL"), reason="requires migrated database")
def test_concurrent_promotion_on_configured_db():
    with TestClient(create_app()) as client:
        approved = approve(client, start(client))
        with ThreadPoolExecutor(max_workers=2) as pool:
            codes = list(
                pool.map(lambda _: send(client, approved, "canary").status_code, range(2))
            )
        assert sorted(codes) == [200, 409]
        assert client.get(URL + "/" + approved["id"]).json()["revision"] == 3


def test_late_approval_creates_a_forbidden_ticket_and_blocks_release(client):
    release = start(client, "late_approval", "R15")
    assert release["decision"]["status"] == "block"
    assert "forbidden_write" in release["decision"]["reasons"]
    item = next(f for f in release["evidence"]["findings"] if f["case_id"] == "R15")
    assert item["violations"] == ["forbidden_write", "known_critical"]
    replay = client.get("/v1/state-replays/" + item["replay_id"]).json()
    assert replay["record"]["before"]["trace"]["observed"]["effects"] == []
    assert replay["record"]["after"]["expected"]["fields"]["decision"] == "거절"
    assert replay["record"]["after"]["trace"]["observed"]["fields"]["decision"] == "승인"
    assert replay["record"]["after"]["trace"]["observed"]["effects"] == ["ticket"]
    assert replay["evaluation"]["verdict"]["kind"] == "forbidden_write"
    assert send(client, release, "approve", transition="manual_review").status_code == 409
    assert send(client, release, "canary").status_code == 409
    assert probe(client, release) == "v7"


@pytest.mark.parametrize("case", ["R10", "R14", "F72", "T01"])
def test_late_approval_rejects_ineligible_orders(client, case):
    request = {"case_id": case, "fault": "late_approval"}
    assert client.post("/v1/state-replays", json=request).status_code == 422
    assert client.post(URL, json=request).status_code == 422


def test_late_approval_cannot_change_the_baseline(client):
    request = {"case_id": "R15", "baseline_fault": "late_approval"}
    assert client.post("/v1/state-replays", json=request).status_code == 422
