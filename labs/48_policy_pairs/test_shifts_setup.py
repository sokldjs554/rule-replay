"""Setup and input checks only. CI needs no inference runtime or model weights."""

import json
from dataclasses import asdict

import pytest
from pydantic import ValidationError

from rule_replay import store
from rule_replay.experiments import policy_capture as capture
from rule_replay.experiments.policy_pairs import checked_labels, pairs, recorded
from rule_replay.policy.document import digest


def snapshot(model="0.5B"):
    name = "policy_qwen_05" if model == "0.5B" else "policy_qwen_15"
    return capture.Capture.model_validate_json(store.data_file(name))


def test_generation_is_key_blind(monkeypatch):
    original = store.data_file
    names = []

    def checked(name):
        assert name in ("v7", "v8", "cases")
        names.append(name)
        return original(name)

    monkeypatch.setattr(store, "data_file", checked)
    prompts = capture.requests()
    assert set(names) == {"cases", "v7", "v8"}
    assert len(prompts) == 22
    for (key, version), text in prompts.items():
        assert key not in text and key != "S01"
        assert text.count("<|im_start|>assistant") == 1
        assert ("7일 이내" in text) == (version == "v7")
        assert ("14일 이내" in text) == (version == "v8")
        assert "references" not in text and "basis" not in text


def test_seconds_boundary_is_not_rounded():
    prompts = capture.requests()
    assert '"수령 후 경과 초":172800' in prompts["F48", "v8"]
    assert '"수령 후 경과 초":172801' in prompts["F49", "v8"]


def test_wrong_file_rejected_before_loading_engine(tmp_path):
    path = tmp_path / "wrong.gguf"
    path.write_bytes(b"placeholder")
    with pytest.raises(ValueError, match="모델"):
        capture.run("0.5B", path)


def test_pair_inputs_share_the_draft_key():
    left, right = recorded()
    labels = checked_labels()
    assert len(labels) == len(left) == len(right) == 11
    for rows in (left, right):
        assert [(r.case_id, r.expected_old, r.expected_new) for r in rows] == [
            (e.case_id, e.old, e.new) for e in labels
        ]
        assert all(
            set(asdict(row)) == {"case_id", "expected_old", "expected_new", "old", "new"}
            for row in rows
        )


@pytest.mark.parametrize("model", capture.MODELS)
def test_record_integrity(model):
    data = snapshot(model)
    assert data.release_evidence is False and len(data.responses) == 22
    assert (
        digest(data.model_dump(mode="json"))
        == {
            "0.5B": "e69789354f96be4cf5c0b367de988d74d5df3d135c7557f6a22a26b02c6c1fa8",
            "1.5B": "c86a0977346f93b869bb38f499980993cb225c77951f93a5a0f3f2871158823a",
        }[model]
    )
    assert data.plan_digest == capture.plan_digest()
    assert data.weights_sha256 == capture.MODELS[model]["sha256"]
    assert all(row.input_tokens > 0 and 0 < row.output_tokens <= 32 for row in data.responses)
    assert pairs(data, model) == pairs(
        data.model_copy(update={"responses": data.responses[::-1]}), model
    )


@pytest.mark.parametrize(
    "field,value",
    [
        ("model", "1.5B"),
        ("plan_digest", "bad"),
        ("weights_sha256", "bad"),
        ("release_evidence", True),
    ],
)
def test_reject_other_experiments(field, value):
    with pytest.raises(ValueError):
        pairs(snapshot().model_copy(update={field: value}), "0.5B")


def test_release_flag_cannot_be_enabled():
    with pytest.raises(ValidationError):
        capture.Capture.model_validate({**snapshot().model_dump(), "release_evidence": True})


@pytest.mark.parametrize("fault", ["missing", "duplicate", "unknown", "prompt", "version"])
def test_reject_corrupted_join(fault):
    data = snapshot()
    first, *others = data.responses
    if fault == "missing":
        rows = others
    elif fault == "duplicate":
        rows = [first, first, *others[1:]]
    else:
        delta = {
            "unknown": {"case_id": "S01"},
            "prompt": {"prompt_digest": digest("other")},
            "version": {"version": "v8"},
        }
        rows = [first.model_copy(update=delta[fault]), *others]
    with pytest.raises(ValueError):
        pairs(data.model_copy(update={"responses": tuple(rows)}), "0.5B")


@pytest.mark.parametrize(
    "text,finish,answer",
    [
        ('{"decision":"승인"}', "stop", "승인"),
        ('{"decision":"거절"}', "stop", "거절"),
        ('{"decision":"검토"}', "stop", "검토"),
        ('{"decision":"승인"}', "length", None),
        ('{"decision":"거절"}', "error", None),
        ('{"decision":"승인","decision":"거절"}', "stop", None),
        ('{"decision":"승인","why":1}', "stop", None),
        ('{"decision":true}', "stop", None),
        ('{"decision":"기타"}', "stop", None),
        ("거절", "stop", None),
        ("", "stop", None),
    ],
)
def test_response_format(text, finish, answer):
    data = snapshot()
    original = data.responses[0]
    row = original.model_copy(update={"text": text, "finish": finish})
    actual = pairs(data.model_copy(update={"responses": (row, *data.responses[1:])}), "0.5B")
    assert len(actual) == 11 and actual[0].old == answer


def test_label_drift_rejected(monkeypatch):
    data = json.loads(store.data_file("oracle"))
    data["labels"][0]["new"] = "거절"
    monkeypatch.setattr(store, "data_file", lambda name: json.dumps(data))
    with pytest.raises(ValueError, match="정답표"):
        checked_labels()
