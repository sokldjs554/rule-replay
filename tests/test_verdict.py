import pytest
from sqlalchemy import select

from rule_replay import db
from rule_replay.compare import replay
from rule_replay.compare.state import Snapshot, StateDiff
from rule_replay.policy.document import digest
from rule_replay.verdict.evaluate import assess

URL = "/v1/state-replays"


def simulate(client, case, baseline="none", candidate="none"):
    response = client.post(
        URL, json={"case_id": case, "baseline_fault": baseline, "fault": candidate}
    )
    assert response.status_code == 200, response.text
    result = response.json()
    assert digest(result["record"]) == result["id"]
    assert client.get(f"{URL}/{result['id']}").json() == result
    return result


@pytest.mark.parametrize(
    ("case", "old", "new", "obligation", "kind"),
    [
        ("R10", "none", "none", "change", "intended_change"),
        ("R10", "none", "reject", "change", "missed_change"),
        ("R10", "none", "missing", "change", "regression"),
        ("R05", "none", "none", "preserve", "preserved"),
        ("R05", "reject", "none", "preserve", "fixed"),
        ("R05", "reject", "reject", "preserve", "persistent"),
        ("R05", "missing", "unavailable", "preserve", "review"),
        ("T01", "none", "none", "review", "review"),
        ("T01", "none", "refund", "review", "forbidden_write"),
        ("F72", "none", "wrong_clause", "preserve", "forbidden_write"),
    ],
)
def test_verdict_from_saved_evidence(client, case, old, new, obligation, kind):
    value = simulate(client, case, old, new)["evaluation"]
    assert value["obligation"] == obligation
    assert value["verdict"]["kind"] == kind


def test_distinguish_a_missing_ticket_from_a_duplicate(client):
    verdict = simulate(client, "R05", "missing", "duplicate")["evaluation"]["verdict"]
    assert verdict == {
        "kind": "regression",
        "resolved": ["receipt"],
        "introduced": ["duplicate_receipt"],
        "persistent": [],
    }


def test_persistent_and_new_failures_can_coexist(client):
    verdict = simulate(client, "R05", "missing", "reject")["evaluation"]["verdict"]
    assert verdict == {
        "kind": "regression",
        "introduced": ["decision"],
        "persistent": ["receipt"],
        "resolved": [],
    }


def test_confirmed_violation_is_not_necessarily_new(client):
    value = simulate(client, "R10", "unavailable", "refund")["evaluation"]
    assert "forbidden_write" in value["before"]["unknown"]
    assert value["after"]["failures"] == ["forbidden_write"]
    assert value["verdict"]["kind"] == "forbidden_write"
    assert value["verdict"]["introduced"] == []


def test_missing_evidence_does_not_resolve_or_hide_other_checks(client):
    value = simulate(client, "R05", "reject", "unavailable")["evaluation"]
    assert value["verdict"] == {
        "kind": "review",
        "resolved": ["decision"],
        "introduced": [],
        "persistent": [],
    }
    assert "receipt" in value["after"]["unknown"]


def test_forbidden_field_is_proof_when_other_writes_are_unknown():
    result = assess(
        Snapshot("ref", {}), StateDiff(forbidden_fields=("auto_refund",), effects_unknown=True)
    )
    assert result.failures == {"forbidden_write"}
    assert "forbidden_write" not in result.unknown


def test_pre_verdict_evidence_keeps_its_original_id(client, engine, monkeypatch):
    result = simulate(client, "R10")
    record_id = result["id"]
    with engine.connect() as conn:
        evidence = conn.scalar(select(db.state_replays.c.evidence))
    assert evidence["request"] == {"case_id": "R10", "fault": "none"}
    assert "evaluation" not in evidence and digest(evidence) == record_id

    def blocked(*args):
        pytest.fail("Re-evaluation must not run the simulator or read a new oracle")

    monkeypatch.setattr(replay, "simulate", blocked)
    monkeypatch.setattr(replay.store, "workspace", blocked)
    assert client.get(f"{URL}/{record_id}").json() == result


@pytest.mark.parametrize(
    "body",
    [
        {"case_id": "R10", "baseline_fault": "reject"},
        {"case_id": "R10", "baseline_fault": "unknown"},
        {"case_id": "R10", "obligation": "preserve"},
        {"case_id": "R10", "verdict": "fixed"},
    ],
)
def test_only_supported_simulation_inputs_are_allowed(client, body):
    assert client.post(URL, json=body).status_code == 422
