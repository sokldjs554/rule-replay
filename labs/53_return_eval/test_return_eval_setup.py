"""Verify the blind capture and join with synthetic examples only."""

import json
from datetime import datetime, timedelta

import pytest

from rule_replay import store
from rule_replay.experiments import policy_capture as cpu
from rule_replay.experiments import return_inputs as inputs
from rule_replay.experiments import return_trial as trial
from rule_replay.holdout import return_pool as pool
from rule_replay.models import KST, Policy
from rule_replay.policy.document import digest


@pytest.fixture
def sample():
    start = datetime(2027, 1, 2, 23, 30, tzinfo=KST)
    order = pool.Order(
        id="demo",
        family="group42",
        question="가상 반품 신청",
        product="general",
        purchase=start,
        receipt=start + timedelta(hours=2),
        requested=start + timedelta(days=10),
    )
    policies = tuple(Policy.model_validate_json(store.data_file(v)) for v in cpu.VERSIONS)
    return (order,), policies


def capture(orders, policies):
    return cpu.Capture(
        model="0.5B",
        weights_sha256=cpu.MODELS["0.5B"]["sha256"],
        plan_digest=pool.PLAN,
        release_evidence=False,
        responses=tuple(
            cpu.Response(
                case_id=k,
                version=v,
                prompt_digest=digest(text),
                finish="stop",
                text='{"decision":"승인"}',
                input_tokens=100,
                output_tokens=7,
            )
            for (k, v), text in trial.prompts(orders, policies).items()
        ),
    )


def test_pinned_design():
    assert pool.commitment() == trial.ROUND
    assert cpu.plan_digest(focused=True) == pool.PLAN
    assert trial.MODEL == "0.5B"
    assert len({trial.ROUND, trial.KEY, inputs.CAPTURE}) == 3
    assert all(len(bytes.fromhex(x)) == 32 for x in (trial.ROUND, trial.KEY, inputs.CAPTURE))


def test_inference_has_no_labels_or_ids(sample, monkeypatch):
    monkeypatch.setattr(store, "data_file", lambda *_: pytest.fail("생성 중 추가 파일을 읽음"))
    prompts = trial.prompts(*sample)
    assert list(prompts) == [("demo", "v7"), ("demo", "v8")]
    for text in prompts.values():
        assert "가상 반품 신청" in text
        assert not any(x in text for x in ("group42", "demo", "expected", trial.KEY, "ruling"))
    assert trial.predictions(capture(*sample), *sample) == {
        ("demo", "v7"): ("승인", "거절"),
        ("demo", "v8"): ("승인", "승인"),
    }


@pytest.mark.parametrize(
    "finish,text",
    [
        ("length", '{"decision":"승인"}'),
        ("error", ""),
        ("stop", "invalid"),
        ("stop", '{"decision":"검토","decision":"승인"}'),
    ],
)
def test_missing_stays_missing(sample, finish, text):
    cap = capture(*sample)
    first, last = cap.responses
    updated = cap.model_copy(
        update={"responses": (first.model_copy(update=dict(finish=finish, text=text)), last)}
    )
    assert trial.predictions(updated, *sample)["demo", "v7"] == (None, None)


@pytest.mark.parametrize(
    "field,value",
    [
        ("model", "1.5B"),
        ("plan_digest", "wrong"),
        ("weights_sha256", "wrong"),
        ("release_evidence", True),
    ],
)
def test_model_drift(sample, field, value):
    with pytest.raises(ValueError):
        trial.predictions(capture(*sample).model_copy(update={field: value}), *sample)


@pytest.mark.parametrize(
    "change", ["order", "duplicate", "missing", "prompt_digest", "version", "case_id"]
)
def test_pair_binding(sample, change):
    cap = capture(*sample)
    first, last = cap.responses
    rows = {"order": (last, first), "duplicate": (first, first), "missing": (first,)}.get(
        change, (first, last.model_copy(update={change: "other"}))
    )
    with pytest.raises(ValueError):
        trial.predictions(cap.model_copy(update={"responses": rows}), *sample)


def test_no_overwrite(tmp_path):
    path = tmp_path / "existing"
    path.write_text("preserve")
    with pytest.raises(ValueError, match="기존"):
        trial.collect(tmp_path, tmp_path, path)
    assert path.read_text() == "preserve"


@pytest.mark.parametrize("change", ["source", "missing", "content"])
def test_reject_before_opening_labels(tmp_path, monkeypatch, sample, change):
    path = tmp_path / "output"
    if change == "source":
        path.write_text(capture(*sample).model_dump_json())
    if change == "content":
        path.write_text('{"sensitive":"private-text"}')
    monkeypatch.setattr(trial, "inputs", lambda _: sample)
    monkeypatch.setattr(inputs, "_answers", lambda *_: pytest.fail("정답을 먼저 읽음"))
    with pytest.raises(ValueError) as err:
        inputs.load_rows(tmp_path, tmp_path, tmp_path, path)
    assert "private-text" not in str(err.value)


def test_reconstructed_key_must_match(tmp_path, monkeypatch):
    fake = {"answers": []}
    (tmp_path / inputs.resolution.FINAL).write_text(json.dumps(fake))
    monkeypatch.setattr(inputs.resolution, "run", lambda *a, **k: {"key_digest": digest(fake)})
    with pytest.raises(ValueError, match="조정"):
        inputs._answers(tmp_path, tmp_path, tmp_path)


def test_join_runs_after_both_checks(sample, tmp_path, monkeypatch):
    order = sample[0][0]
    orders = tuple(order.model_copy(update={"id": f"Q{i}"}) for i in range(48))
    policies = sample[1]
    cap = capture(orders, policies)
    path = tmp_path / "test"
    path.write_text(cap.model_dump_json())
    monkeypatch.setattr(inputs, "CAPTURE", digest(cap.model_dump(mode="json")))
    monkeypatch.setattr(trial, "inputs", lambda _: (orders, policies))
    real = trial.check_prediction
    calls = []

    def check(facts, value):
        calls.append(facts)
        return real(facts, value)

    def labels(*_):
        assert len(calls) == 96
        return {(o.id, v): "검토" for o in orders[::-1] for v in ("v8", "v7")}

    monkeypatch.setattr(trial, "check_prediction", check)
    monkeypatch.setattr(inputs, "_answers", labels)
    data = inputs.load_rows(tmp_path, tmp_path, tmp_path, path)
    assert len(data) == 96
    assert data[0] == inputs.Row("Q0", "v7", "general_8_14", "검토", "승인", "거절")
    assert data[-1] == inputs.Row("Q47", "v8", "general_8_14", "검토", "승인", "승인")


@pytest.mark.parametrize(
    "k,n", [(0, 0), (-1, 2), (2, 1), (True, 1), (1, True), (1.0, 3), (None, 2)]
)
def test_interval_bad(k, n):
    with pytest.raises(ValueError):
        inputs.wilson(k, n)


def test_interval_endpoints():
    assert inputs.wilson(0, 1) == pytest.approx((0, 0.7934506856227626))
    assert inputs.wilson(1, 1) == pytest.approx((0.20654931437723745, 1))
    assert inputs.wilson(1, 2) == pytest.approx((0.09453120573423074, 0.9054687942657693))
