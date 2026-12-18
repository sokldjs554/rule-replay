"""The web report replays measured records. No model runtime is needed in CI."""

import json
from copy import deepcopy

import pytest

from rule_replay.experiments.benchmark import DATA
from rule_replay.experiments.report import score_capture
from rule_replay.policy.document import digest

URL = "/v1/experiments/compare"
RUN = {
    "family": "F",
    "case_id": "F72",
    "repeat": 0,
    "success": False,
    "latency_ms": 12,
    "cost_microusd": 45,
}
ARM = {
    "mode": "replay",
    "policy": "v8",
    "prompt": "p12",
    "retrieval": "cosine",
    "model": "m1",
    "runs": [RUN],
}


def test_same_capture_reproduces_paired_results(client):
    data = client.get("/v1/experiments/returns").json()
    assert data == client.get("/v1/experiments/returns").json()
    assert data["metric"] == "clause-top1" and data["mode"] == "live"
    assert len(data["capture"]["observations"]) == 165
    assert {k: v["factor"] for k, v in data["comparisons"].items()} == {
        "AB": "policy",
        "BC": "prompt",
        "BD": "retrieval",
        "BE": "model",
    }
    assert data["paired_latency"] == {
        "BE": {
            "planned": 33,
            "paired": 33,
            "incomplete": 0,
            "faster": 21,
            "tied": 0,
            "slower": 12,
            "p50_delta_us": -275,
            "p95_delta_us": 1251,
            "p99_delta_us": 2437,
        }
    }
    assert data["comparisons"]["BE"]["pairs"] == 33
    assert data["comparisons"]["BE"]["families"] == 11
    assert data["paired_families"]["BE"] == {
        "both_pass": 9,
        "improved": 0,
        "regressed": 2,
        "both_fail": 0,
        "incomplete": 0,
        "delta": -2 / 11,
        "p_exact": 0.5,
    }
    assert data["paired_families"]["AB"]["p_exact"] == 1.0
    assert data["comparisons"]["BE"]["ci95"] == pytest.approx([-5 / 11, 0])
    assert data["cost_scope"] == "external-api-only"
    cases = {c["id"]: c for c in data["cases"]}
    assert "S01" not in cases

    def arm(code):
        rows = []
        for obs in data["capture"]["observations"]:
            if obs["arm"] != code:
                continue
            case = cases[obs["case_id"]]
            rows.append(
                dict(
                    family=case["family"],
                    case_id=case["id"],
                    repeat=obs["repeat"],
                    success=case["expected"] == obs["prediction"],
                    latency_ms=(obs["latency_us"] + 500) // 1000,
                    cost_microusd=0,
                )
            )
        return {**data["configs"][code], "mode": "live", "runs": rows[::-1]}

    for (left, right), comparison in data["comparisons"].items():
        response = client.post(URL, json={"baseline": arm(left), "candidate": arm(right)})
        assert response.status_code == 200 and response.json() == comparison


def test_billed_failures_and_zero_success(client):
    candidate = ARM | {"model": "m2", "runs": [RUN | {"success": True}]}
    result = client.post(URL, json={"baseline": ARM, "candidate": candidate}).json()
    assert result["baseline"]["total_microusd"] == 45
    assert result["baseline"]["per_success_microusd"] is None
    assert result["candidate"]["per_success_microusd"] == 45
    assert result["ci95"] == [1, 1]


@pytest.mark.parametrize(
    "changes",
    [
        {"mode": "live"},
        {"prompt": "different"},
        {"model": "m1"},
        {"runs": []},
        {"runs": [RUN, RUN]},
        {"runs": [RUN | {"repeat": 1}]},
        {"runs": [RUN | {"success": "false"}]},
        {"runs": [RUN | {"cost_microusd": None}]},
        {"runs": [RUN | {"latency_ms": True}]},
        {"runs": [RUN | {"repeat": -1}]},
        {"private": "secret"},
        {"runs": [RUN] * 501},
    ],
)
def test_reject_invalid_pairs_and_redact_input(client, changes):
    body = {"baseline": ARM, "candidate": ARM | {"model": "m2"} | changes}
    response = client.post(URL, json=body)
    assert response.status_code == 422 and "secret" not in response.text


@pytest.mark.parametrize("draws", [0, True, 5001])
def test_bound_server_sampling(client, draws):
    body = {"baseline": ARM, "candidate": ARM | {"model": "m2"}, "draws": draws}
    assert client.post(URL, json=body).status_code == 422


@pytest.mark.parametrize("fault", ["stale", "tamper", "missing", "duplicate", "repeat", "case"])
def test_reject_stale_or_incomplete_capture_even_for_matching_arms(fault):
    raw = json.loads(DATA.joinpath("retrieval_runs.json").read_text(encoding="utf8"))
    rows = raw["observations"]
    if fault == "stale":
        raw["source"] = "0" * 64
    if fault == "tamper":
        rows[0]["latency_us"] += 1
    if fault == "missing":
        rows[:] = [r for r in rows if r["case_id"] != "F72"]
    if fault == "duplicate":
        rows.append(deepcopy(rows[0]))
    if fault == "repeat":
        rows[0]["repeat"] = 20
    if fault == "case":
        rows[0]["case_id"] = "unknown"
    if fault != "tamper":
        raw.pop("digest")
        raw["digest"] = digest(raw)
    with pytest.raises(ValueError):
        score_capture(raw)
