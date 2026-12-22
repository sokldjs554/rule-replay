"""Verify the public projection and boundary cases beyond the submitted lab."""

import json
from collections import Counter
from itertools import product

import pytest

from rule_replay import store
from rule_replay.experiments.policy_pairs import PolicyPair
from rule_replay.experiments.policy_report import report
from rule_replay.experiments.shifts import classify_shift, compare_models
from rule_replay.showcase import build

URL = "/v1/experiments/policy-pairs"


def test_archived_api_and_public_projection_agree(client):
    response = client.get(URL)
    assert response.status_code == 200
    doc = response.json()
    assert doc == report().model_dump(mode="json")
    assert doc == json.loads(build.evidence(build.revision()))["policy_pairs"]
    assert doc["dataset"] == "returns-dev-01" and doc["oracle"] == "r1-draft"
    assert doc["release_evidence"] is False
    assert doc["comparison"]["comparable"] == len(doc["orders"]) == 11
    assert doc["comparison"]["delta"] == 0
    assert doc["comparison"]["regressed"] == doc["comparison"]["improved"] == []
    assert "prompt_digest" not in response.text and "weights_sha256" not in response.text
    assert client.post(URL, json={}).status_code == 405


@pytest.mark.parametrize(
    "side,counts,old",
    [
        ("baseline", {"exact": 3, "both_wrong": 6, "misdirected": 1, "recovered": 1}, 4),
        (
            "candidate",
            {"exact": 3, "both_wrong": 3, "missed": 3, "regression": 1, "recovered": 1},
            7,
        ),
    ],
)
def test_shift_distribution_and_counts(side, counts, old):
    data = report().model_dump(mode="json")
    rows = data["orders"]
    assert Counter(row[side]["shift"]["kind"] for row in rows) == counts
    scores = data[side]
    assert (scores["exact"], scores["correct_old"], scores["correct_new"]) == (3, old, 4)
    assert scores["missing_new"] == scores["unsafe"] == 0
    assert all(row[side]["new"] != "승인" for row in rows)
    assert {row["case_id"] for row in rows if row[side]["shift"]["kind"] == "exact"} == {
        "R15",
        "F72",
        "F49",
    }


@pytest.mark.parametrize("name", ["policy_qwen_05", "policy_qwen_15"])
def test_modified_answers_do_not_reach_demo_or_api(monkeypatch, client, name):
    read = store.data_file
    doc = json.loads(read(name))
    doc["responses"][0]["text"] = '{"decision":"승인"}'
    monkeypatch.setattr(
        store, "data_file", lambda key: json.dumps(doc) if key == name else read(key)
    )
    result = client.get(URL)
    assert result.status_code == 503 and "responses" not in result.text
    with pytest.raises(ValueError, match="응답 기록"):
        build.evidence(build.revision())


def test_exhaustive_pairing_safety_and_direction():
    labels = ("승인", "거절", "검토")
    predictions = (*labels, None)
    for old, new in product(labels, repeat=2):
        rows = [PolicyPair("order", old, new, a, b) for a, b in product(predictions, repeat=2)]
        for row in rows:
            shift = classify_shift(row)
            assert (shift.kind == "exact") == ((row.old, row.new) == (old, new))
            assert (shift.kind == "incomplete") == (None in (row.old, row.new))
            if row.new is None:
                assert shift.unsafe is None
            else:
                assert shift.unsafe == (row.new == "승인" and new in ("거절", "검토"))
        for a, b in product(rows, repeat=2):
            result = compare_models((a,), (b,))
            reversed_result = compare_models((b,), (a,))
            assert result.improved == reversed_result.regressed
            assert result.cleared_unsafe == reversed_result.new_unsafe
            assert result.comparable == int(None not in (a.old, a.new, b.old, b.new))
            assert bool(result.unknown_safety) == (None in (a.new, b.new))
            if not result.comparable:
                assert result.delta is None
            else:
                assert result.delta == int((b.old, b.new) == (old, new)) - int(
                    (a.old, a.new) == (old, new)
                )
