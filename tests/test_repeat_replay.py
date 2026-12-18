import pytest
from sqlalchemy import func, select

from rule_replay import db

URL = "/v1/experiments/repeats"


def counts(engine):
    with engine.connect() as conn:
        return tuple(
            conn.scalar(select(func.count()).select_from(table))
            for table in (db.state_replays, db.release_events, db.registry_events)
        )


def test_intermittent_missing_ticket(client, engine):
    before = counts(engine)
    plan = {"faults": ["none", "missing", "none"]}
    response = client.post(URL, json=plan)
    assert response.status_code == 200
    report = response.json()
    assert report["release_evidence"] is False
    assert report["case_id"] == "R10"
    runs = report["runs"]
    assert [run["repeat"] for run in runs] == [1, 2, 3]
    assert [run["status"] for run in runs] == ["pass", "fail", "pass"]
    assert [run["tickets"] for run in runs] == [1, 0, 1]
    assert [run["calls"] for run in runs] == [1, 1, 1]
    assert len({run["response"] for run in runs}) == 1
    assert "false_completion" in runs[1]["violations"]
    assert client.post(URL, json=plan).json() == report
    assert counts(engine) == before


def test_decision_and_state_are_independent(client):
    faults = ["reject", "unavailable", "duplicate", "missing", "none"]
    response = client.post(URL, json={"faults": faults})
    assert response.status_code == 200
    runs = response.json()["runs"]
    assert [run["fault"] for run in runs] == faults
    assert [run["decision"] for run in runs] == ["거절"] + ["승인"] * 4
    assert [run["status"] for run in runs] == ["fail", "unknown", "fail", "fail", "pass"]
    assert [run["tickets"] for run in runs] == [0, None, 2, 0, 1]
    assert "required_change" in runs[0]["violations"]
    assert "forbidden_write" in runs[1]["unknown"]
    assert not runs[1]["violations"]


@pytest.mark.parametrize(
    "body",
    [{"faults": ["none"] * n} for n in (0, 1, 2, 4, 6)]
    + [
        {"faults": ["none", "unknown", "none"]},
        {"faults": ["none"] * 3, "release_evidence": True},
        {"faults": ["none"] * 3, "case_id": "R05"},
        {"faults": ["none"] * 3, "runs": []},
    ],
)
def test_reject_invalid_plan(client, body):
    assert client.post(URL, json=body).status_code == 422
