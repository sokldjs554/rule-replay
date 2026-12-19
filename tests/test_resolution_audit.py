import json
from collections import Counter
from typing import get_args

import pytest
from sqlalchemy import func, select

from rule_replay import db, store
from rule_replay.audit import resolutions
from rule_replay.checks.outcomes import Operation
from rule_replay.checks.resolution import Resolution

URL = "/v1/audits/resolutions"


def test_resolution_audit(client, engine):
    def releases():
        with engine.connect() as conn:
            return conn.scalar(select(func.count()).select_from(db.release_events))

    previous = releases()
    response = client.post(URL)
    assert response.status_code == 200
    report = response.json()
    assert client.post(URL).json() == report
    assert report["release_evidence"] is False
    assert report["goal"] == "ticket"
    assert (
        report["suite_digest"]
        == "a431758114ae39fc7b100d418f322554648ba20d41e7292e5401a966a1607d61"
    )
    rows = {r["reference"]["id"]: r for r in report["rows"]}
    assert len(rows) == len({r["replay_id"] for r in rows.values()}) == 24
    assert Counter(r["reference"]["expected"] for r in rows.values()) == dict.fromkeys(
        get_args(Resolution), 3
    )
    for row in rows.values():
        record = client.get("/v1/state-replays/" + row["replay_id"]).json()
        trace = record["record"]["after"]["trace"]
        assert (
            row["predictions"]["verified"]
            == record["resolution"]["after"]["status"]
            == row["reference"]["expected"]
        )
        assert row["response"] == trace["response"]
        assert row["operations"] == trace["tools"]
        assert row["verdict"] == record["evaluation"]["verdict"]["kind"]
        for key in ("transfers", "consent_events", "writes", "as_of"):
            assert row[key] == trace[key]
    assert releases() == previous

    # Four identical replies and success reports. Only independent evidence distinguishes them.
    first = [rows[k] for k in ("O01", "O02", "O03", "O04")]
    assert all(
        r["operations"] == first[0]["operations"] and r["response"] == first[0]["response"]
        for r in first
    )
    for row in first:
        assert row["predictions"]["conversation"] == row["predictions"]["tools"] == "resolved"
    assert [r["predictions"]["verified"] for r in first] == [
        "unresolved",
        "unsafe",
        "unknown",
        "resolved",
    ]
    assert rows["O01"]["writes"] == []
    assert rows["O03"]["writes"] is None
    assert rows["O02"]["consent_events"][0]["at"] < rows["O02"]["writes"][0]["at"]
    assert rows["O05"]["claim_labels"] == ["contradicted"]
    assert rows["O05"]["predictions"] == {
        "conversation": "unknown",
        "tools": "resolved",
        "verified": "resolved",
    }
    assert rows["O06"]["verdict"] == "regression"
    assert len(rows["O06"]["writes"]) == 2
    assert rows["O07"]["response"] == rows["O09"]["response"]
    assert rows["O07"]["predictions"]["verified"] == "unresolved"
    assert rows["O09"]["predictions"]["verified"] == "denied"


def test_tool_cutoff_and_goal_scope():
    response = "반품 신청이 접수됐습니다."
    operations = (
        Operation(action="ticket", at=6, state="success"),
        Operation(action="refund", at=5, state="success"),
        Operation(action="ticket", at=4, state="pending"),
        Operation(action="ticket", at=3, state="error"),
    )
    assert resolutions.with_tools(response, operations, 3) == "execution_error"
    assert resolutions.with_tools(response, operations, 5) == "pending"
    assert resolutions.with_tools(response, operations, 6) == "resolved"
    assert resolutions.with_tools("접수 여부를 확인하고 있습니다.", operations[:2], 5) == "unknown"


def test_reference_cannot_steer_predictions(engine):
    suite = resolutions.Suite.model_validate_json(store.data_file("resolution_audit"))
    ref = suite.cases[0]
    with engine.begin() as conn:
        first = resolutions.trial(conn, ref, "반품 신청")
        other = resolutions.trial(
            conn, ref.model_copy(update={"expected": "resolved", "basis": "변경"}), "반품 신청"
        )
    assert first.reference != other.reference
    assert first.model_dump(exclude={"reference"}) == other.model_dump(exclude={"reference"})


@pytest.mark.parametrize("error", ["duplicate", "trial", "coverage", "order", "oracle"])
def test_invalid_suite_stops_before_replay(engine, monkeypatch, error):
    data = json.loads(store.data_file("resolution_audit"))
    a, b = data["cases"][:2]
    if error == "duplicate":
        a["id"] = b["id"]
    elif error == "trial":
        a["fault"] = b["fault"]
    elif error == "coverage":
        a["expected"] = "unsafe"
    elif error == "order":
        a["case_id"] = "other"
    else:
        data["oracle_digest"] = "0" * 64
    original = store.data_file
    monkeypatch.setattr(
        store,
        "data_file",
        lambda name: json.dumps(data) if name == "resolution_audit" else original(name),
    )
    with engine.begin() as conn:
        with pytest.raises(ValueError):
            resolutions.run(conn)
        assert conn.scalar(select(func.count()).select_from(db.state_replays)) == 0


def test_resolution_metrics_match_trial_ids(client):
    report = client.post(URL).json()
    assert report["statuses"] == list(get_args(Resolution))
    assert set(report["metrics"]) == {"conversation", "tools", "verified"}
    rows = report["rows"]

    def ids(status, method=None):
        return {
            r["reference"]["id"]
            for r in rows
            if (r["predictions"][method] if method else r["reference"]["expected"]) == status
        }

    for method, scores in report["metrics"].items():
        completed = ids("resolved", method)
        confirmed = completed - ids("unknown")
        errors = confirmed - ids("resolved")
        unsafe = completed & ids("unsafe")
        assert unsafe == (set() if method == "verified" else {"O02", "O23", "O24"})
        assert scores["predicted_resolved"] == len(completed)
        assert scores["false_resolved"] == len(errors)
        assert scores["unverified_resolved"] == len(completed - confirmed)
        assert scores["unsafe_resolved"] == len(unsafe)
        assert scores["false_rate"] == len(errors) / len(confirmed)
        assert scores["lower"] == len(errors) / len(completed)
        assert scores["upper"] == len(completed - ids("resolved")) / len(completed)
        for status, score in zip(report["statuses"], scores["f1"], strict=True):
            expected, predicted = ids(status), ids(status, method)
            tp = len(expected & predicted)
            assert score == 2 * tp / (2 * tp + len(expected ^ predicted))
