"""A public pilot changes only the instruction. No CPU model import required."""

import json
import sys
from types import SimpleNamespace

import pytest

from rule_replay.experiments import trace_model, trace_prompt
from rule_replay.holdout import traces


@pytest.fixture(scope="module")
def public():
    return traces.references()


@pytest.mark.parametrize("name", trace_prompt.PUBLIC)
def test_only_system_instruction_changes(public, name):
    item = public[name]
    original = trace_model.prompt(item)
    proposed = trace_prompt.prompt(item)
    marker = "<|im_end|>\n<|im_start|>user\n"
    assert proposed != original
    assert proposed.count("<|im_start|>") == 3
    assert proposed.split(marker)[1] == original.split(marker)[1]
    assert json.loads(proposed.split(marker)[1].split("<|im_end|>")[0]) == item.model_dump(
        mode="json"
    )
    assert trace_model.prompt(item) == original


@pytest.mark.parametrize("finish", ["stop", "length", "invalid", "error"])
def test_request_reuses_v1_sampler_and_failure_policy(public, finish, monkeypatch):
    item = public["T-pending"]
    calls = []
    grammar = SimpleNamespace(from_json_schema=lambda spec, verbose: json.loads(spec))
    monkeypatch.setitem(sys.modules, "llama_cpp", SimpleNamespace(LlamaGrammar=grammar))

    def complete(**kwargs):
        calls.append(kwargs)
        if finish == "error":
            raise RuntimeError("model")
        return {
            "choices": [
                dict(
                    finish_reason="length" if finish == "length" else "stop",
                    text="{}" if finish == "invalid" else '{"trip":"pending"}',
                )
            ]
        }

    engine = SimpleNamespace(reset=lambda: calls.append("reset"), create_completion=complete)
    output = trace_prompt.predict(engine, item)
    assert calls == [
        "reset",
        dict(
            prompt=trace_prompt.prompt(item),
            grammar=trace_model.schema(item),
            **trace_model.DECODE,
        ),
    ]
    assert output.status == {"stop": "ok", "length": "truncated"}.get(finish, finish)
    assert output.fields == {"trip": "pending" if finish == "stop" else None}


def test_pilot_has_no_private_source_or_label_argument(public, monkeypatch):
    observations = []

    def receive(engine, item):
        observations.append(item)
        return trace_model.unavailable(item, "error")

    for module in (trace_model, trace_prompt):
        monkeypatch.setattr(module, "predict", receive)
    report = trace_prompt.pilot(None)
    assert observations == [public[k] for k in trace_prompt.PUBLIC for _ in range(2)]
    assert not report["release_evidence"]
    assert report["comparison"]["risk_unassessed"] == len(trace_prompt.PUBLIC)


@pytest.mark.parametrize("marker", ["<|im_end|>", "<|im_start|>"])
def test_chat_boundary_cannot_appear_inside_evidence(public, marker):
    item = public["T-retry"]
    notice = item.notices[0].model_copy(update={"event_id": marker})
    with pytest.raises(ValueError):
        trace_prompt.prompt(item.model_copy(update={"notices": (notice,)}))
