"""The approval path must honor the initial sample policy on every read and action."""

import pytest
from test_release import URL, approve, probe, review_pair, send

from rule_replay.experiments.inference_stats import zero_event_bound
from rule_replay.holdout import freeze
from rule_replay.release import evidence, observe, service
from rule_replay.release.sampling_stats import Counts, Trial, assess


def test_same_evidence_distinct_bundles_no_downgrade(client, engine):
    body = {"case_id": "R10", "review_id": review_pair(client)}
    normal = client.post(URL, json=body).json()
    strict = client.post(URL, json={**body, "sample_policy": "high_risk"}).json()
    sampling = strict["evidence"]["sampling"]
    assert sampling["assessment"] == {
        "counts": {"families": 11, "independent": 0, "violations": 0, "unknown": 0},
        "status": "hold",
        "upper": None,
    }
    assert len(sampling["trials"]) == 11
    assert all(
        r["source"] == "development" and r["outcome"] == "clear" for r in sampling["trials"]
    )
    assert {k: v for k, v in sampling.items() if k not in ("assessment", "trials")} == {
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
    assert sampling["assessment"]["counts"]["families"] == len(sampling["trials"]) == 11
    assert sampling["assessment"]["status"] == "hold"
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
        {"sampling": {"assessment": {"status": "sufficient"}}},
        {"trials": [{"id": "x", "family": "A", "source": "independent", "outcome": "clear"}]},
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


@pytest.mark.parametrize(
    ("fault", "status", "outcome"),
    [
        ("missing", "block", "violation"),
        ("unavailable", "hold", "unknown"),
        ("no_receipt", "hold", "unknown"),
    ],
)
def test_assessment_recomputed_from_verified_evidence(client, fault, status, outcome):
    response = client.post(
        URL, json={"case_id": "R10", "sample_policy": "high_risk", "fault": fault}
    )
    assert response.status_code == 201
    result = response.json()
    sampling = result["evidence"]["sampling"]
    report = sampling["assessment"]
    assert report["status"] == result["decision"]["status"] == status
    assert report["upper"] is None
    assert report["counts"] == {
        "families": 11,
        "independent": 0,
        "violations": int(outcome == "violation"),
        "unknown": int(outcome == "unknown"),
    }
    issues = [t for t in sampling["trials"] if t["outcome"] != "clear"]
    assert issues == [dict(id="R10", family="R10", source="development", outcome=outcome)]
    assert client.get(URL + "/" + result["id"]).json()["evidence"]["sampling"] == sampling


def test_group_mixed_results_before_counting():
    records = [
        evidence.Finding(
            case_id="A",
            replay_id="a",
            fault="unavailable",
            violations=(),
            unknown=("forbidden_write",),
        ),
        evidence.Finding(
            case_id="B",
            replay_id="b",
            fault="missing",
            violations=("false_completion", "known_critical"),
            unknown=("forbidden_write",),
        ),
    ]
    with pytest.raises(ValueError, match="Unbound sample"):
        evidence.development_trials(records, {"A": "G"})
    rows = evidence.development_trials(records, {"A": "G", "B": "G"})
    assert assess(rows).counts == Counts(1, 0, 1, 0)


def test_assessment_is_required_but_does_not_replace_approval(client, monkeypatch):
    # Only a test double supplies independent trials. The API never accepts them.
    project = evidence.development_trials

    def supplement(n):
        def with_trials(*args):
            return project(*args) + tuple(
                Trial(f"case{i}", f"family{i}", "independent", "clear") for i in range(n)
            )

        return with_trials

    body = {"case_id": "R10", "sample_policy": "high_risk", "review_id": review_pair(client)}
    monkeypatch.setattr(evidence, "development_trials", supplement(299))
    result = client.post(URL, json=body).json()
    assert result["evidence"]["sufficient_sample"]
    sample = result["evidence"]["sampling"]
    assert sample["fixed_families"] == 11 and sample["verified_independent"] == 299
    assert sample["assessment"]["counts"]["families"] == 310
    assert result["decision"]["status"] == "hold" and "approval" in result["decision"]["reasons"]
    assert send(client, result, "canary").status_code == 409
    approved = approve(client, result)
    monkeypatch.setattr(evidence, "development_trials", supplement(298))
    refreshed = client.get(URL + "/" + result["id"]).json()
    assert refreshed["stale"] and "sample" in refreshed["decision"]["reasons"]
    assert refreshed["evidence"]["sampling"]["assessment"]["upper"] > 0.01
    assert send(client, approved, "canary").status_code == 409
    assert probe(client, approved) == "v7"
