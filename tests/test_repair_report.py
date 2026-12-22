"""Check the learner's decisions across all valid single-order inputs and both surfaces."""

import json
from itertools import product

import pytest

from rule_replay import store
from rule_replay.experiments.policy_pairs import PolicyPair
from rule_replay.experiments.repair import assess_repair, summarize_repairs
from rule_replay.experiments.repair_inputs import Trial
from rule_replay.experiments.repair_report import report
from rule_replay.showcase import build

URL = "/v1/experiments/policy-repairs"


def test_public_repairs_match_api(client):
    response = client.get(URL)
    assert response.status_code == 200
    doc = response.json()
    assert doc == report().model_dump(mode="json")
    assert doc == json.loads(build.evidence(build.revision()))["policy_repairs"]
    assert doc["oracle"] == "r1-draft" and doc["release_evidence"] is False
    assert client.post(URL, json={}).status_code == 405
    for field in ("prompt_digest", "weights_sha256", "input_tokens", "responses"):
        assert field not in response.text
    first, second = doc["models"]
    for model in (first, second):
        assert len(model["orders"]) == 11 and model["correct_new"] == 8
        assert model["summary"]["recoverable"] == 7
        assert model["summary"]["action"] == "block"
        assert model["summary"]["incomplete"] == []
    assert first["summary"]["recovered"] == ["F48", "R00", "R05", "R07", "R08", "R10", "R14"]
    assert first["summary"]["regressed"] == ["F72", "R10", "R15", "T01"]
    assert first["summary"]["new_unsafe"] == ["F72", "R15"]
    assert second["summary"]["recovered"] == ["F48", "R00", "R05", "R07", "R14"]
    assert second["summary"]["regressed"] == ["T01"]
    assert second["summary"]["unsafe_after"] == []


@pytest.mark.parametrize(
    "name", ["policy_qwen_05", "policy_qwen_15", "policy_focus_05", "policy_focus_15"]
)
def test_reject_modified_recordings(client, monkeypatch, name):
    read = store.data_file
    doc = json.loads(read(name))
    doc["responses"][0]["text"] += " "
    monkeypatch.setattr(store, "data_file", lambda k: json.dumps(doc) if k == name else read(k))
    response = client.get(URL)
    assert response.status_code == 503 and "responses" not in response.text
    with pytest.raises(ValueError, match="응답 기록"):
        build.evidence(build.revision())


def test_all_single_order_effects():
    labels = ("승인", "거절", "검토")
    predictions = (*labels, None)
    for v7, v8 in product(labels, repeat=2):
        for a, b, c, d in product(predictions, repeat=4):
            trial = Trial(PolicyPair("x", v7, v8, a, b), PolicyPair("x", v7, v8, c, d))
            effect = assess_repair(trial)
            result = summarize_repairs((trial,))
            lost = []
            missing = []
            for version, expected, start, end in (("v7", v7, a, c), ("v8", v8, b, d)):
                if None in (start, end):
                    missing.append(version)
                elif start == expected != end:
                    lost.append(version)
            assert effect.lost_versions == tuple(lost)
            assert effect.missing_versions == tuple(missing)
            risk = v8 != "승인" and d == "승인"
            assert effect.unsafe_after is (None if d is None else risk)
            assert effect.new_unsafe is (None if None in (b, d) else risk and b != "승인")
            comparable = v8 == "승인" and None not in (b, d)
            if comparable:
                expected_status = {
                    (False, False): "still_missed",
                    (False, True): "recovered",
                    (True, False): "lost",
                    (True, True): "kept",
                }[b == v8, d == v8]
            else:
                expected_status = "unknown" if v8 == "승인" else "not_eligible"
            assert effect.approval == expected_status
            assert result.recoverable == int(comparable and b != v8)
            assert result.recovery_rate == (float(d == v8) if comparable and b != v8 else None)
            assert bool(result.recovered) == (expected_status == "recovered")
            assert bool(result.unsafe_after) == risk
            assert bool(result.new_unsafe) == (effect.new_unsafe is True)
            assert bool(result.regressed) == bool(lost)
            assert bool(result.incomplete) == bool(missing)
            assert (result.action == "block") == bool(risk or lost)
            assert (result.action == "candidate") == bool(
                result.recovered and not missing and not lost
            )


def test_only_public_fields_are_exported():
    doc = report().model_dump(mode="json")
    assert set(doc) == {"dataset", "oracle", "release_evidence", "models"}
    for model in doc["models"]:
        assert set(model) == {"model", "summary", "correct_new", "orders"}
        assert set(model["summary"]) == {
            "recoverable",
            "recovered",
            "recovery_rate",
            "unsafe_after",
            "new_unsafe",
            "regressed",
            "incomplete",
            "action",
        }
        for order in model["orders"]:
            assert set(order) == {"question", "basis", "trial", "effect"}
            assert set(order["effect"]) == {
                "approval",
                "unsafe_after",
                "new_unsafe",
                "lost_versions",
                "missing_versions",
            }
            assert set(order["trial"]) == {"before", "after"}
            for row in order["trial"].values():
                assert set(row) == {"case_id", "expected_old", "expected_new", "old", "new"}
