"""Check integer minima against the full confidence bounds and the interactive calculator."""

from dataclasses import asdict

import pytest

from rule_replay.experiments.closure_bounds import upper_limit
from rule_replay.experiments.closure_inputs import COVERAGE_FLOOR, MAX_CASES, RISK_CAP, TAIL_ALPHA
from rule_replay.experiments.sample_sizing import minimum_n, plan_sample
from rule_replay.experiments.sizing_types import examples

PATH = "/v1/experiments/trace-sizing"


@pytest.mark.parametrize(
    "metric,k",
    [
        ("error", 0),
        ("escape", 1),
        ("error", 35),
        ("escape", 78),
        ("error", 79),
        ("coverage", 0),
        ("coverage", 110),
        ("coverage", 1914),
        ("coverage", 1915),
    ],
)
def test_full_inversion_matches_both_sides_of_the_cutoff(metric, k):
    def acceptable(n):
        upper = upper_limit(k, n, TAIL_ALPHA)
        return (1 - upper >= COVERAGE_FLOOR) if metric == "coverage" else (upper < RISK_CAP)

    n = minimum_n(metric, k)
    if n is None:
        assert not acceptable(MAX_CASES)
    else:
        assert acceptable(n) and not acceptable(n - 1)


@pytest.mark.parametrize("name", list(examples()))
def test_api_uses_same_scenarios_as_demo(client, name):
    scenario = examples()[name]
    resp = client.post(PATH, json=asdict(scenario))
    assert resp.status_code == 200
    data = resp.json()
    plan = plan_sample(scenario)
    assert data["plan"] == asdict(plan)
    assert data["scenario"] == asdict(scenario)
    assert data["total"] == plan.total
    assert (data["source"], data["release_evidence"]) == ("synthetic", False)
    if plan.total is None:
        assert data["lab40"] is None and data["shortfall"] is None
    else:
        assert data["shortfall"] == max(0, plan.total - scenario.budget)
        assert data["lab40"]["issues"] == (["observed_unsafe"] if scenario.unsafe_allowed else [])


@pytest.mark.parametrize("bad", [-1, 10001, True, False, 1.5, 1.0, "2", None, []])
def test_request_rejects_invalid_counts_before_computation(client, bad):
    data = asdict(examples()["clean"])
    for key in data:
        assert client.post(PATH, json={**data, key: bad}).status_code == 422


def test_no_injected_evidence_or_missing_fields(client):
    data = asdict(examples()["clean"])
    assert client.post(PATH, json={**data, "release_evidence": True}).status_code == 422
    assert client.post(PATH, json={"budget": 1}).status_code == 422


def test_budget_changes_do_not_reclassify_projected_risk(client, monkeypatch):
    from rule_replay.experiments import recheck_results, trace_model

    def forbidden(*args, **kwargs):
        pytest.fail("calculator accessed a model or calibration records")

    monkeypatch.setattr(recheck_results, "recorded", forbidden)
    monkeypatch.setattr(trace_model, "load", forbidden)
    results = [
        client.post(PATH, json=dict(unsafe_allowed=2, safe_held=8, budget=b)).json()
        for b in (1551, 1552)
    ]
    assert [d["plan"]["status"] for d in results] == ["over_budget", "within_budget"]
    assert [d["shortfall"] for d in results] == [1, 0]
    assert results[0]["plan"]["projected"] == results[1]["plan"]["projected"]
    for d in results:
        assert d["lab40"]["issues"] == ["observed_unsafe"]
        assert d["total"] == 1552
