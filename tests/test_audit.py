from itertools import product

import pytest
from sqlalchemy import func, select

from rule_replay import db
from rule_replay.audit.report import Input, check


def test_exhaustive_error_table():
    table = [
        ["correct", "false_block", "abstained"],
        ["missed_violation", "correct", "abstained"],
        ["unverified"] * 3,
    ]
    causes = {
        "111": "ambiguous",
        "101": "retrieval",
        "011": "tool",
        "001": "joint",
        "110": "inconsistent",
        "100": "inconsistent",
        "010": "inconsistent",
        "1?0": "inconsistent",
        "?10": "inconsistent",
    }
    values = {"1": True, "0": False, "?": None}
    for i, expected in enumerate(["pass", "block", None]):
        for j, observed in enumerate(["pass", "block", "hold"]):
            for r, t, b in product(values, repeat=3):
                result = check(
                    Input(
                        expected=expected,
                        observed=observed,
                        retrieval_fixed=values[r],
                        tool_fixed=values[t],
                        joint_fixed=values[b],
                    )
                )
                assert result.category == table[i][j]
                cause = (
                    causes.get(r + t + b, "unknown")
                    if i < 2 and j < 2 and i != j
                    else "not_applicable"
                )
                assert result.candidate == cause


@pytest.mark.parametrize(
    "patch", [{"expected": "hold"}, {"retrieval_fixed": 1}, {"secret": "private"}]
)
def test_strict_error_review(client, patch):
    body = {"expected": "pass", "observed": "block", "tool_fixed": True, "joint_fixed": False}
    endpoint = "/v1/checks/error-review"
    assert client.post(endpoint, json=body).json() == {
        "category": "false_block",
        "candidate": "inconsistent",
    }
    bad = client.post(endpoint, json={**body, **patch})
    assert bad.status_code == 422 and "private" not in bad.text


def test_audit_reuses_records_without_authorizing_release(client, engine):
    path = "/v1/audits/returns"
    report = client.post(path).json()
    assert report == client.post(path).json()
    assert report["counts"]["rr"] == {"correct": 7, "abstained": 1, "unverified": 1}
    grades = {
        (x["reference"]["case_id"], x["reference"]["fault"]): x["grades"] for x in report["rows"]
    }
    assert grades["R10", "none"]["combined"]["finding"] == {
        "category": "false_block",
        "candidate": "retrieval",
    }
    missing = grades["R05", "missing"]["combined"]
    assert missing["finding"] == {"category": "missed_violation", "candidate": "tool"}
    assert missing["trials"] == {"retrieval": "pass", "tool": "block", "joint": "block"}
    assert grades["R05", "withdrawn"]["combined"]["finding"]["candidate"] == "unknown"
    assert grades["R05", "unavailable"]["rr"]["finding"]["category"] == "abstained"
    assert grades["T01", "none"]["rr"]["finding"]["category"] == "unverified"
    with engine.connect() as conn:
        assert conn.scalar(select(func.count()).select_from(db.release_events)) == 0
        assert conn.scalar(select(func.count()).select_from(db.state_replays)) == 9
