"""CI checks only the blind harness, with deliberately arbitrary routing callbacks."""

from dataclasses import replace

import pytest
from retry_demo import REQUESTS, demo_key

from rule_replay.experiments import retry_inputs as inputs
from rule_replay.experiments.retry_inputs import replay, validate_rows

A, B, C, D = REQUESTS


def test_labels_only_after_routing_and_only_used_tokens_count():
    events = []

    def route(facts, original, ask):
        events.append((facts, original))
        return ask() if len(events) in (2, 4) else original

    def key():
        assert events == [(r.facts, r.original) for r in REQUESTS]
        events.append("key")
        return dict(reversed(list(demo_key().items())))

    result = replay(REQUESTS, route, key)
    assert len(events) == 5
    assert (result.extra_input_tokens, result.extra_output_tokens) == (51, 12)
    assert [r.called for r in result.rows] == [False, True, False, True]
    assert [r.reply for r in result.rows] == [None, "거절", None, "승인"]
    assert [r.shadow for r in result.rows] == ["거절", "거절", "거절", "승인"]
    assert [r.expected for r in result.rows] == ["승인", "승인", "거절", "검토"]
    assert [r.baseline.outcome for r in result.rows] == ["검토", "승인", "거절", "검토"]


def test_absent_answer_is_still_a_call():
    data = (replace(A, assisted=None), B)
    result = replay(data, lambda f, o, ask: ask(), lambda: dict(list(demo_key().items())[:2]))
    assert result.rows[0].called and result.rows[0].reply is None
    assert result.extra_input_tokens == 46
    assert result.extra_output_tokens == 12


def test_skipped_replies_are_not_in_traces_and_callbacks_expire():
    saved = []

    def route(facts, original, ask):
        saved.append(ask)
        return original

    first = replay(REQUESTS, route, demo_key)
    other = replay(tuple(replace(r, assisted=None) for r in REQUESTS), route, demo_key)
    assert first == other
    assert first.extra_input_tokens == first.extra_output_tokens == 0
    for ask in saved:
        with pytest.raises(ValueError):
            ask()


@pytest.mark.parametrize("swallow", [True, False])
def test_double_call_cannot_be_hidden(swallow):
    def bad(facts, original, ask):
        reply = ask()
        if swallow:
            with pytest.raises(ValueError):
                ask()
        else:
            ask()
        return reply

    with pytest.raises(ValueError):
        replay(REQUESTS, bad, lambda: pytest.fail("정답표 접근"))


@pytest.mark.parametrize("value", ["", "채택", 1, False, object()])
def test_invalid_result_never_opens_key(value):
    with pytest.raises(ValueError):
        replay(REQUESTS, lambda *args: value, lambda: pytest.fail("정답표 접근"))


@pytest.mark.parametrize(
    "rows",
    [
        (),
        [],
        [A, B],
        (A,),
        (A, A),
        (A, B, C, C),
        (A, D),
        (A, object()),
        (A, replace(B, version="v9")),
        (A, replace(B, order_id="bad key")),
        (A, replace(B, original="")),
        (A, replace(B, assisted="")),
        (A, replace(B, facts=replace(B.facts, limit=0))),
        (A, replace(B, input_tokens=-1)),
        (A, replace(B, output_tokens=False)),
        (A, replace(B, output_tokens=None)),
    ],
)
def test_invalid_inputs_fail_before_first_route(rows):
    with pytest.raises(ValueError):
        replay(rows, lambda *args: pytest.fail("함수 호출"), lambda: pytest.fail("정답표 접근"))


@pytest.mark.parametrize(
    "labels",
    [
        None,
        {},
        {**demo_key(), ("Extra", "v8"): "승인"},
        {**demo_key(), ("DemoA", "v8"): None},
        {**demo_key(), ("DemoA", "v8"): "OK"},
    ],
)
def test_label_scope(labels):
    with pytest.raises(ValueError):
        replay(REQUESTS, lambda f, o, a: o, lambda: labels)


@pytest.mark.parametrize(
    "patch",
    [
        {"called": 1},
        {"reply": "승인"},
        {"shadow": "승낙"},
        {"expected": None},
        {"original": True},
        {"order_id": "_ "},
        {"version": "v5"},
        {"facts": None},
        {"called": True, "reply": "오류"},
    ],
)
def test_invalid_trace_shape(patch):
    rows = replay(REQUESTS, lambda f, o, a: o, demo_key).rows
    with pytest.raises(ValueError):
        validate_rows((replace(rows[0], **patch), *rows[1:]))


def test_control_drift_aborts_before_predictions(monkeypatch, tmp_path):
    from types import SimpleNamespace

    monkeypatch.setattr(inputs.return_trial, "inputs", lambda folder: ((), ()))
    monkeypatch.setattr(inputs.return_inputs, "_capture", lambda path: "source")
    monkeypatch.setattr(
        inputs.deadline_inputs, "read_capture", lambda path: SimpleNamespace(control="drift")
    )
    with pytest.raises(ValueError, match="재실행"):
        inputs.load_requests(tmp_path, tmp_path, tmp_path)


def test_bad_coverage_rejected(monkeypatch, tmp_path):
    from types import SimpleNamespace

    monkeypatch.setattr(inputs.return_trial, "inputs", lambda folder: ((), ()))
    monkeypatch.setattr(inputs.return_inputs, "_capture", lambda path: "source")
    monkeypatch.setattr(
        inputs.deadline_inputs, "read_capture", lambda path: SimpleNamespace(control="source")
    )
    monkeypatch.setattr(inputs.deadline_trial, "predict", lambda *args: ({}, {}))
    with pytest.raises(ValueError, match="범위"):
        inputs.load_requests(tmp_path, tmp_path, tmp_path)


def test_bind_raw_responses_and_usage_by_order_and_version(monkeypatch, tmp_path):
    from types import SimpleNamespace

    orders = tuple(SimpleNamespace(id=f"Sample{i}", scenario=lambda: None) for i in range(48))
    policies = tuple(SimpleNamespace(version=v) for v in ("v7", "v8"))
    keys = [(o.id, p.version) for o in orders for p in policies]
    control = {key: ("거절", "검토") for key in keys}
    alternate = {key: ("승인", "거절") if key[1] == "v7" else ("검토", "검토") for key in keys}
    responses = tuple(
        SimpleNamespace(case_id=k, version=v, input_tokens=i + 100, output_tokens=i + 1)
        for i, (k, v) in enumerate(keys)
    )
    frozen = SimpleNamespace(control="source", assisted=SimpleNamespace(responses=responses))
    monkeypatch.setattr(inputs.return_trial, "inputs", lambda folder: (orders, policies))
    monkeypatch.setattr(inputs.return_inputs, "_capture", lambda path: "source")
    monkeypatch.setattr(inputs.deadline_inputs, "read_capture", lambda path: frozen)
    monkeypatch.setattr(inputs.deadline_trial, "predict", lambda *args: (control, alternate))
    monkeypatch.setattr(inputs, "project", lambda *args: SimpleNamespace(facts=A.facts))
    monkeypatch.setattr(inputs.return_inputs, "_answers", lambda *args: pytest.fail("정답표 접근"))
    rows = inputs.load_requests(tmp_path, tmp_path, tmp_path)
    assert len(rows) == 96
    assert rows[0] == inputs.Request("Sample0", "v7", A.facts, "거절", "승인", 100, 1)
    assert rows[-1] == inputs.Request("Sample47", "v8", A.facts, "거절", "검토", 195, 96)
