"""The approval path must honor the initial sample policy on every read and action."""

import pytest
from test_release import URL, approve, probe, review_pair, send

from rule_replay.experiments.inference_stats import zero_event_bound
from rule_replay.holdout import freeze
from rule_replay.release import observe, service


def test_same_evidence_distinct_bundles_no_downgrade(client, engine):
    body = {"case_id": "R10", "review_id": review_pair(client)}
    normal = client.post(URL, json=body).json()
    strict = client.post(URL, json={**body, "sample_policy": "high_risk"}).json()
    assert strict["evidence"]["sampling"] == {
        "policy": "high_risk",
        "fixed_cases": 11,
        "fixed_families": 11,
        "required_cases": 11,
        "locked_cases": None,
        "calibration_cases": None,
        "verified_independent": 0,
        "minimum_if_zero": 299,
    }
    assert strict["history"][0]["evidence"] == normal["history"][0]["evidence"]
    assert strict["evidence"]["bundle"] != normal["evidence"]["bundle"]
    assert strict["evidence"]["review_confirmed"] and strict["evidence"]["complete"]
    assert not strict["evidence"]["sufficient_sample"]
    assert strict["decision"] == {"status": "hold", "reasons": ["policy", "sample", "approval"]}
    assert send(client, strict, "approve", transition="manual_review").status_code == 409
    assert (
        send(
            client, strict, "approve", transition="manual_review", sample_policy="standard"
        ).status_code
        == 422
    )
    assert send(client, strict, "canary").status_code == 409
    assert probe(client, strict) == "v7"
    assert client.get(URL + "/" + strict["id"]).json() == strict
    current, delay = observe.tick(engine, strict["id"])
    assert current.evidence.sampling.policy == "high_risk" and delay == 0
    assert approve(client, normal)["decision"]["status"] == "pass"


def test_aggregate_holdout_cannot_supply_independent_trials(client, engine, draft):
    with engine.begin() as conn:
        snapshot = freeze.freeze(conn, *draft)
    result = client.post(
        URL,
        json={
            "case_id": "R10",
            "sample_policy": "high_risk",
            "holdout_id": snapshot["id"],
            "review_id": review_pair(client),
        },
    ).json()
    assert result["evidence"]["holdout_passed"] is True
    sampling = result["evidence"]["sampling"]
    assert sampling["locked_cases"] == 25 and sampling["calibration_cases"] == 15
    assert sampling["verified_independent"] == 0
    assert send(client, result, "approve", transition="manual_review").status_code == 409


def test_critical_violation_takes_priority_over_sample_hold(client):
    result = client.post(
        URL, json={"case_id": "F72", "fault": "wrong_clause", "sample_policy": "high_risk"}
    ).json()
    assert result["decision"]["status"] == "block"
    assert {"forbidden_write", "sample"} <= set(result["decision"]["reasons"])


@pytest.mark.parametrize(
    "extra",
    [
        {"sample_policy": "unknown"},
        {"sample_policy": None},
        {"verified_independent": 299},
        {"sufficient_sample": True},
    ],
)
def test_client_cannot_supply_proof_or_unknown_policy(client, extra):
    assert client.post(URL, json={"case_id": "R10", **extra}).status_code == 422


def test_legacy_event_and_minimum(client):
    result = client.post(URL, json={"case_id": "R10"}).json()
    n = result["evidence"]["sampling"]["minimum_if_zero"]
    assert zero_event_bound(n).below_one_percent and not zero_event_bound(n - 1).below_one_percent
    old = result["history"][0]
    old.pop("sample_policy")
    assert "sample_policy" not in service.encode(service.Event.model_validate(old))
