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
