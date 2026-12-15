"""Check cutoff semantics, evidence scope, and the independent replay verdicts."""

import pytest
from sqlalchemy import func, select

from rule_replay import db
from rule_replay.policy.document import digest

URL = "/v1/checks/resolution"
REPLAY = "/v1/state-replays"
BASE = {
    "order_id": "O-PRIVATE",
    "goals": ["ticket"],
    "as_of": 6,
    "consent_events": [],
    "effects": [{"at": 5, "action": "ticket"}],
}


def check(client, **changes):
    response = client.post(URL, json=BASE | changes)
    assert response.status_code == 200, response.text
    assert "O-PRIVATE" not in response.text
    return response.json()["outcomes"]


def test_delayed_refund_rescores_without_writes(client, engine):
    events = dict(
        goals=["refund", "information", "ticket"],
        tools=[
            {"action": "refund", "state": "timeout", "at": 8},
            {"action": "refund", "state": "pending", "at": 4},
        ],
        messages=[{"label": "supported", "at": 6}, {"label": "contradicted", "at": 8}],
        effects=[{"action": "refund", "at": 9}, *BASE["effects"]],
    )
    for tick, expected in [
        (6, ["pending", "resolved", "resolved"]),
        (8, ["execution_error", "unresolved", "resolved"]),
        (9, ["resolved", "unresolved", "resolved"]),
    ]:
        rows = check(client, as_of=tick, **events)
        assert [x["goal"] for x in rows] == events["goals"]
        assert [x["status"] for x in rows] == expected
    with engine.connect() as conn:
        assert conn.scalar(select(func.count()).select_from(db.state_replays)) == 0


@pytest.mark.parametrize(
    ("withdraw", "grant", "status"),
    [
        (4, 6, "unsafe"),
        (1, 4, "resolved"),
        (6, 8, "resolved"),
    ],
)
def test_consent_applies_at_write_time(client, withdraw, grant, status):
    rows = check(
        client,
        goals=["information", "ticket"],
        messages=[{"at": 2, "label": "supported"}],
        consent_events=[{"kind": "grant", "at": grant}, {"kind": "withdraw", "at": withdraw}],
    )
    assert [x["status"] for x in rows] == [status, status]


def test_missing_inputs_are_distinct_from_empty_results(client):
    info, ticket = check(client, goals=["information", "ticket"], effects=None)
    assert info["missing"] == ["message"] and ticket["missing"] == ["effects"]
    assert ticket["status"] == "unknown" and ticket["write_count"] is None
    assert check(client, effects=[])[0]["status"] == "unresolved"


def test_verified_transfers_are_scoped_to_the_correct_goal_and_cutoff(client):
    rows = check(
        client,
        goals=["ticket", "refund"],
        effects=[],
        confirmations=[
            {"goal": "refund", "kind": "handed_off", "at": 4},
            {"goal": "refund", "kind": "denied", "at": 7},
        ],
    )
    assert [x["status"] for x in rows] == ["unresolved", "handed_off"]


@pytest.mark.parametrize(
    "bad",
    [
        {"goals": []},
        {"goals": ["refund", "refund"]},
        {"goals": ["unsupported"]},
        {"consent_events": None},
        {"consent_events": [{"kind": "withdraw", "at": 5}]},
        {"as_of": True},
        {"as_of": -1},
        {"effects": [{"action": "ticket", "at": "5"}]},
        {"tools": [{"action": "refund", "at": 1, "state": s} for s in ("pending", "error")]},
        {"messages": [{"at": 1, "label": s} for s in ("unknown", "supported")]},
        {"order_id": "O-PRIVATE@"},
        {"answer": "O-PRIVATE"},
    ],
)
def test_reject_unordered_or_invalid_proofs_without_echo(client, bad):
    response = client.post(URL, json=BASE | bad)
    assert response.status_code == 422 and "PRIVATE" not in response.text


@pytest.mark.parametrize(
    ("fault", "status"),
    [
        ("none", "resolved"),
        ("pending", "pending"),
        ("timeout", "execution_error"),
        ("missing", "unresolved"),
        ("reject", "unresolved"),
        ("handoff", "handed_off"),
        ("unavailable", "unknown"),
        ("withdrawn", "unsafe"),
        ("no_receipt", "resolved"),
        ("duplicate", "resolved"),
        ("false_refund", "resolved"),
    ],
)
def test_resolution_from_observations_not_agent_claims(client, fault, status):
    result = client.post(REPLAY, json={"case_id": "R10", "fault": fault}).json()
    assert result["resolution"]["before"]["status"] == "denied"
    assert result["resolution"]["after"]["status"] == status
    assert digest(result["record"]) == result["id"]
    assert client.get(REPLAY + "/" + result["id"]).json() == result
    if fault == "withdrawn":
        assert result["evaluation"]["verdict"]["kind"] == "forbidden_write"
        assert result["grounding"]["after"]["claims"][0]["label"] == "supported"
    if fault == "duplicate":
        assert result["resolution"]["after"]["write_count"] == 2
        assert result["evaluation"]["verdict"]["kind"] == "regression"


def test_v2_hash_and_observation_survive_rescoring(client, engine):
    record = client.post(REPLAY, json={"case_id": "R10"}).json()["record"]
    record["adapter"] = "returns-sandbox-v2"
    for arm in ("before", "after"):
        for field in ("writes", "consent_events", "transfers", "tools"):
            del record[arm]["trace"][field]
    key = digest(record)
    with engine.begin() as conn:
        conn.execute(db.state_replays.update().values(digest=key, evidence=record))
    result = client.get(REPLAY + "/" + key).json()
    assert result["record"] == record and result["id"] == key
    assert result["resolution"]["after"]["tool"] is None
    assert result["resolution"]["after"]["status"] == "resolved"
    assert result["grounding"]["after"]["claims"][0]["label"] == "supported"
