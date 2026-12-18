import pytest

from rule_replay.experiments.benchmark import inputs

URL = "/v1/experiments/quote"
PLAN = {
    "repeats": 3,
    "calls_per_run": 1,
    "retries": 1,
    "input_tokens": 1000,
    "output_tokens": 250,
    "baseline": {"input_nusd": 1000, "output_nusd": 4000},
    "candidate": {"input_nusd": 2000, "output_nusd": 8000},
}


def test_quote_only(client):
    response = client.post(URL, json=PLAN)
    assert response.status_code == 200
    assert response.json() == {
        "mode": "estimate-only",
        "source": inputs()[2],
        "cases": 11,
        "base_calls": 66,
        "max_calls": 132,
        "base_microusd": 198000,
        "max_microusd": 396000,
        "baseline_microusd": 132000,
        "candidate_microusd": 264000,
    }


def test_five_repeats_and_retry_limit(client):
    data = client.post(URL, json=PLAN | {"repeats": 5, "calls_per_run": 4, "retries": 3}).json()
    assert data["base_calls"] == 440
    assert data["max_calls"] == 1760
    assert data["max_microusd"] == 5280000


def test_round_each_arm_up_once(client):
    plan = PLAN | {
        "input_tokens": 1,
        "output_tokens": 1,
        "retries": 0,
        "baseline": {"input_nusd": 0, "output_nusd": 1},
        "candidate": {"input_nusd": 30, "output_nusd": 1},
    }
    result = client.post(URL, json=plan).json()
    # 33 nUSD and 1023 nUSD, each arm can be reserved separately.
    assert result["baseline_microusd"] == 1
    assert result["candidate_microusd"] == 2
    assert result["max_microusd"] == result["base_microusd"] == 3


@pytest.mark.parametrize(
    "patch",
    [
        {"repeats": 4},
        {"repeats": 3.0},
        {"retries": -1},
        {"retries": 4},
        {"retries": True},
        {"calls_per_run": 0},
        {"calls_per_run": 5},
        {"input_tokens": 0},
        {"output_tokens": 1000001},
        {"baseline": {"input_nusd": 1}},
        {"candidate": {"input_nusd": 1, "output_nusd": -1}},
        {"candidate": {"input_nusd": 1, "output_nusd": 1000001}},
        {"cases": 1},
        {"max_microusd": 0},
        {"execute": True},
        {"input_tokens": "1000"},
    ],
)
def test_reject_invalid_plan(client, patch):
    assert client.post(URL, json=PLAN | patch).status_code == 422


def event(job, kind, amount):
    return {"job": job, "kind": kind, "amount": amount}


def test_quote_with_pending_and_duplicate_history(client):
    reserve = event("a", "reserve", 500_000)
    settle = event(" a ", "settle", 250_000)
    history = [reserve, event("b", "reserve", 400_000), settle, settle, reserve]
    budget = {"limit": 1_000_000, "events": history}
    result = client.post(URL, json=PLAN | {"budget": budget})
    assert result.status_code == 200
    assert result.json()["budget"] == {
        "spent": 250_000,
        "reserved": 400_000,
        "available": 350_000,
        "shortfall": 46_000,
        "allowed": False,
    }
    # A confirmed zero charge releases the pending amount.
    history.append(event("b", "settle", 0))
    result = client.post(URL, json=PLAN | {"budget": budget})
    assert result.json()["budget"] == {
        "spent": 250_000,
        "reserved": 0,
        "available": 750_000,
        "shortfall": 0,
        "allowed": True,
    }


@pytest.mark.parametrize(
    ("limit", "retries", "allowed", "shortfall"),
    [
        (396000, 1, True, 0),
        (395999, 1, False, 1),
        (198000, 0, True, 0),
        (198000, 1, False, 198000),
    ],
)
def test_limit_uses_server_maximum(client, limit, retries, allowed, shortfall):
    response = client.post(
        URL, json=PLAN | {"retries": retries, "budget": {"limit": limit, "events": []}}
    )
    assert response.status_code == 200
    data = response.json()["budget"]
    assert data["allowed"] is allowed and data["shortfall"] == shortfall


def test_overrun_and_zero_request(client):
    budget = {"limit": 1, "events": [event("x", "reserve", 1), event("x", "settle", 2)]}
    free = {"input_nusd": 0, "output_nusd": 0}
    result = client.post(URL, json=PLAN | {"baseline": free, "candidate": free, "budget": budget})
    assert result.json()["budget"] == {
        "spent": 2,
        "reserved": 0,
        "available": -1,
        "shortfall": 1,
        "allowed": False,
    }


@pytest.mark.parametrize(
    "patch",
    [
        {"requested": 0},
        {"allowed": True},
        {"limit": True},
        {"limit": 1.0},
        {"limit": -1},
        {"events": [event("secret-job", "settle", 0)]},
        {"events": [event("secret-job", "reserve", 0), event("secret-job", "reserve", 1)]},
        {"events": [event(" ", "reserve", 1)]},
        {"events": [event("x", "reserve", False)]},
        {"events": [event("x", "reserve", 1)] * 1001},
    ],
)
def test_budget_rejects_invalid_or_injected_fields(client, patch):
    response = client.post(URL, json=PLAN | {"budget": {"limit": 0, "events": [], **patch}})
    assert response.status_code == 422
    assert "secret-job" not in response.text
