"""Validate the collection API, representation of rare events and planning boundaries."""

from dataclasses import asdict
from math import expm1, log1p

import pytest

from rule_replay.experiments.closure_inputs import binomial_cdf
from rule_replay.experiments.collection import collection_probability, plan_collection
from rule_replay.experiments.collection_types import Quota, Study, studies

PATH = "/v1/experiments/trace-collection"


@pytest.mark.parametrize("p", [1e-12, 1e-16, 1e-18, 1e-100])
def test_small_positive_rates_survive_reflection(p):
    for n in (1, 10000):
        expected = -expm1(n * log1p(-p))
        assert collection_probability(n, Quota(0, 1), p) == pytest.approx(
            expected, rel=1e-9, abs=0
        )


@pytest.mark.parametrize("p", [0, 0.125, 0.5, 1])
def test_complement_counts_the_other_group_including_boundaries(p):
    for k in range(9):
        assert binomial_cdf(k, 8, p, complement=True) == pytest.approx(binomial_cdf(k, 8, 1 - p))


def test_unattainable_and_underflow_are_distinct():
    result = plan_collection(Study(Quota(1, 1000), 1e-18, 0.5, 95, 10000))
    assert result.at_budget == 0 and result.status == "out_of_range"


@pytest.mark.parametrize("name", list(studies()))
def test_api_matches_lab_and_never_authorizes_release(client, name):
    study = studies()[name]
    resp = client.post(PATH, json=asdict(study))
    assert resp.status_code == 200
    report = resp.json()
    plan = plan_collection(study)
    assert report["plan"] == asdict(plan)
    assert report["study"] == asdict(study)
    assert report["shortfall"] == (
        None if plan.minimum is None else max(0, plan.minimum - study.budget)
    )
    assert report["source"] == "synthetic"
    assert report["unit"] == "eligible_completion_claim"
    assert report["release_evidence"] is False


@pytest.mark.parametrize(
    "changes",
    [
        {"quota": {"unsafe": 1}},
        {"quota": {"safe": True, "unsafe": 1}},
        {"quota": {"safe": 0, "unsafe": 10001}},
        {"quota": {"safe": 0, "unsafe": 0, "extra": 2}},
        {"low": -0.1},
        {"high": 1.1},
        {"low": 0.6},
        {"high": "0.6"},
        {"low": False},
        {"target_pct": 0},
        {"target_pct": 100},
        {"target_pct": 95.0},
        {"target_pct": True},
        {"budget": 10001},
        {"budget": -1},
        {"budget": "1000"},
        {"budget": False},
        {"release_evidence": True},
    ],
)
def test_api_validates_before_planning(client, changes):
    body = {**asdict(studies()["balanced"]), **changes}
    assert client.post(PATH, json=body).status_code == 422


def test_api_uses_only_supplied_inputs(client, monkeypatch):
    from rule_replay.experiments import recheck_results, trace_model

    def forbidden(*args, **kwargs):
        pytest.fail("unexpected model or data access")

    monkeypatch.setattr(recheck_results, "recorded", forbidden)
    monkeypatch.setattr(trace_model, "load", forbidden)
    for budget in (872, 873):
        payload = asdict(Study(Quota(408, 408), 0.5, 0.5, 95, budget))
        result = client.post(PATH, json=payload).json()
        assert result["plan"]["minimum"] == 873
        assert result["shortfall"] == 873 - budget
        assert result["plan"]["previous"] < 0.95 <= result["plan"]["at_minimum"]
