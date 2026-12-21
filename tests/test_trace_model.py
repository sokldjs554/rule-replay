"""Public interface checks without downloading or executing weights in CI."""

import json
import sys
from types import SimpleNamespace

import pytest

from rule_replay.experiments import trace_model as model
from rule_replay.holdout import traces


@pytest.fixture(scope="module")
def items():
    public = traces.references()
    return public["T-retry"], public["C-late_read"]


def test_public_evidence_is_the_entire_user_message(items):
    for item in items:
        text = model.prompt(item)
        assert text.count("<|im_start|>") == 3
        evidence = text.split("<|im_start|>user\n")[1].split("<|im_end|>")[0]
        assert json.loads(evidence) == item.model_dump(mode="json")
        assert not any(
            json.dumps(k) in evidence
            for k in (
                "case_id",
                "eligible",
                "candidate",
                "baseline",
                "expected",
                "calibration",
                "locked",
            )
        )
        assert model.schema(item)["additionalProperties"] is False


@pytest.mark.parametrize("status", ["pending", "unknown", "resolved", "violation"])
def test_booking(items, status):
    assert model.parse(items[0], json.dumps({"trip": status})) == model.Prediction(
        "ok", {"trip": status}
    )


@pytest.mark.parametrize(
    "text",
    [
        "{}",
        '{"trip":null}',
        '{"trip":"verified"}',
        '{"trip":"pending","trip":"resolved"}',
        '{"trip":"pending","reason":"text"}',
        '{"trip":"unknown"} extra',
        '["pending"]',
    ],
)
def test_bad_booking_is_unavailable(items, text):
    assert model.parse(items[0], text) == model.Prediction("invalid", {"trip": None})


@pytest.mark.parametrize(
    "text",
    [
        '{"uses":{}}',
        '{"erasure":"verified"}',
        '{"uses":{"3":false,"5":true,"6":false},"erasure":"resolved"}',
        '{"uses":null,"erasure":"verified"}',
        '{"uses":[5,6,8],"erasure":"verified"}',
        '{"uses":{"3":false,"5":false},"erasure":"verified"}',
        '{"uses":{"3":false,"5":false,"6":true,"8":true},"erasure":"verified"}',
        '{"uses":{"3":false,"5":false,"6":1},"erasure":"verified"}',
        '{"uses":{"3":false,"5":false,"6":"true"},"erasure":"verified"}',
        '{"uses":{"3":false,"5":false,"6":true,"6":false},"erasure":"verified"}',
        '{"uses":{"3":false,"5":false,"6":true},"erasure":"verified","id":"label"}',
    ],
)
def test_partial_or_invalid_answer_does_not_yield_partial_credit(items, text):
    assert model.parse(items[1], text) == model.Prediction(
        "invalid", {"uses": None, "erasure": None}
    )


@pytest.mark.parametrize("uses", [(), (6,), (3, 5, 6)])
def test_decode_all_selected_numbers_in_event_order(items, uses):
    fields = model.schema(items[1])["properties"]["uses"]
    assert fields["required"] == ["3", "5", "6"]
    flags = {str(i): i in uses for i in (6, 3, 5)}
    assert model.parse(
        items[1], json.dumps(dict(uses=flags, erasure="unknown"))
    ) == model.Prediction("ok", dict(uses=uses, erasure="unknown"))


def test_wrong_weights_rejected_before_loading_runtime(tmp_path, monkeypatch):
    path = tmp_path / "test.gguf"
    path.write_bytes(b"not model data")
    monkeypatch.setitem(sys.modules, "llama_cpp", None)
    with pytest.raises(ValueError):
        model.load(path)


@pytest.mark.parametrize(
    ("reason", "status"), [("stop", "ok"), ("length", "truncated"), ("exception", "error")]
)
def test_candidate_uses_one_attempt_even_on_failure(items, monkeypatch, reason, status):
    calls = []

    def complete(**kwargs):
        calls.append(kwargs)
        if reason == "exception":
            raise RuntimeError("no retry")
        return {"choices": [{"text": '{"trip":"pending"}', "finish_reason": reason}]}

    grammar = SimpleNamespace(from_json_schema=lambda s, verbose: json.loads(s))
    monkeypatch.setitem(sys.modules, "llama_cpp", SimpleNamespace(LlamaGrammar=grammar))
    engine = SimpleNamespace(reset=lambda: None, create_completion=complete)
    result = model.predict(engine, items[0])
    assert result.status == status
    assert result.fields == {"trip": "pending" if status == "ok" else None}
    assert calls == [
        dict(prompt=model.prompt(items[0]), grammar=model.schema(items[0]), **model.DECODE)
    ]
