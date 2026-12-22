"""Offline checks for fixed inputs and recordings, independent of the learner functions."""

import json
from datetime import timedelta

import pytest

from rule_replay import store
from rule_replay.experiments import policy_capture as capture
from rule_replay.experiments import policy_focus
from rule_replay.experiments.policy_pairs import pairs, recorded
from rule_replay.experiments.repair_inputs import FOCUSED, recorded_trials
from rule_replay.models import Policy, Scenario


def test_frozen_prompts_without_labels(monkeypatch):
    original = store.data_file

    def public_only(name):
        assert name in {"v7", "v8", "cases"}
        return original(name)

    monkeypatch.setattr(store, "data_file", public_only)
    prompts = capture.requests(focused=True)
    assert len(prompts) == 22
    assert prompts.keys() == capture.requests().keys()
    assert capture.plan_digest(focused=True) == (
        "f117a91426ce5435014991b4bfeecc811608c1383ede4529bc2b209c45ca7736"
    )
    for (key, _), text in prompts.items():
        assert key not in text and "basis" not in text and "references" not in text
        assert text.count("<|im_start|>assistant") == 1
        assert ("[standard]" in text) != ("[fresh]" in text)
        assert '"decision"' not in text.split("<|im_start|>user")[1]


@pytest.mark.parametrize(
    "key,version,expected",
    [
        ("F48", "v8", "limit: 172800 seconds (inclusive)\nelapsed: 172800 seconds"),
        ("F49", "v7", "limit: 172800 seconds (inclusive)\nelapsed: 172801 seconds"),
        ("R08", "v7", "limit: 7 days (inclusive)\nelapsed: 8 days"),
        ("R08", "v8", "limit: 14 days (inclusive)\nelapsed: 8 days"),
        ("T01", "v7", "applicability: confirmed"),
        ("T01", "v8", "applicability: uncertain"),
    ],
)
def test_projection(key, version, expected):
    assert expected in capture.requests(focused=True)[key, version]


def case(key):
    return next(
        Scenario.model_validate(c) for c in json.loads(store.data_file("cases")) if c["id"] == key
    )


def test_subsecond_is_not_rounded():
    order = case("F48")
    late = order.model_copy(update={"requested": order.requested + timedelta(microseconds=1)})
    with pytest.raises(ValueError, match="초 미만"):
        policy_focus.prompt(late, Policy.model_validate_json(store.data_file("v8")))


@pytest.mark.parametrize(
    "changes",
    [
        {"transition": "new_orders_only"},
        {"effective_from": case("T01").requested.date() + timedelta(days=3)},
        {"text": "알 수 없는 조항"},
    ],
)
def test_unsupported_policy(changes):
    policy = Policy.model_validate_json(store.data_file("v8"))
    with pytest.raises(ValueError):
        policy_focus.prompt(case("T01"), policy.model_copy(update=changes))


def test_unrelated_intent():
    with pytest.raises(ValueError):
        policy_focus.prompt(case("S01"), Policy.model_validate_json(store.data_file("v8")))


def snapshot(model):
    return capture.Capture.model_validate_json(store.data_file(FOCUSED[model][0]))


@pytest.mark.parametrize("model", capture.MODELS)
def test_paired_inference(model):
    trials = recorded_trials(model)
    current = snapshot(model)
    assert current.release_evidence is False
    assert len(current.responses) == 22
    assert all(row.finish == "stop" and capture.read_answer(row) for row in current.responses)
    assert len(trials) == len({t.before.case_id for t in trials}) == 11
    assert tuple(t.before for t in trials) == recorded()[0 if model == "0.5B" else 1]
    shuffled = current.model_copy(update={"responses": current.responses[::-1]})
    assert tuple(t.after for t in trials) == pairs(shuffled, model, focused=True)
    for t in trials:
        a, b = t.before, t.after
        assert (a.case_id, a.expected_old, a.expected_new) == (
            b.case_id,
            b.expected_old,
            b.expected_new,
        )


@pytest.mark.parametrize("model", capture.MODELS)
def test_no_mixed_conditions(model):
    with pytest.raises(ValueError):
        pairs(snapshot(model), model)
    with pytest.raises(ValueError):
        pairs(snapshot(model), "0.5B" if model == "1.5B" else "1.5B", focused=True)
    with pytest.raises(ValueError):
        pairs(snapshot(model).model_copy(update={"weights_sha256": "0" * 64}), model, focused=True)


@pytest.mark.parametrize("error", ["missing", "duplicate", "prompt", "id"])
def test_invalid_records(error):
    current = snapshot("0.5B")
    first, *rest = current.responses
    rows = {
        "missing": rest,
        "duplicate": [rest[0], *rest],
        "prompt": [first.model_copy(update={"prompt_digest": "0" * 64}), *rest],
        "id": [first.model_copy(update={"case_id": "unrelated"}), *rest],
    }[error]
    with pytest.raises(ValueError):
        pairs(current.model_copy(update={"responses": tuple(rows)}), "0.5B", focused=True)


@pytest.mark.parametrize("model", capture.MODELS)
def test_edited_output_rejected(model, monkeypatch):
    original = store.data_file
    name = FOCUSED[model][0]
    changed = json.loads(original(name))
    changed["responses"][0]["text"] += " "
    monkeypatch.setattr(
        store, "data_file", lambda key: json.dumps(changed) if key == name else original(key)
    )
    with pytest.raises(ValueError, match="응답 기록"):
        recorded_trials(model)


def test_unknown_model():
    with pytest.raises(ValueError):
        recorded_trials("other")
