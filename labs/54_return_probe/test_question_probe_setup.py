"""Exercise the CPU capture contract without loading model weights or private data."""

from datetime import datetime, timedelta

import pytest
from probe_demo import ROWS

from rule_replay import store
from rule_replay.experiments import policy_capture as cpu
from rule_replay.experiments import policy_focus, probe_inputs, return_inputs, return_trial
from rule_replay.experiments import return_probe as probe
from rule_replay.holdout.return_pool import Order
from rule_replay.models import KST, Policy
from rule_replay.policy.document import digest


@pytest.fixture
def sample():
    start = datetime(2027, 1, 10, tzinfo=KST)
    order = Order(
        id="DemoZ",
        family="synthetic",
        product="general",
        question="반품 신청\n가능한가요?",
        purchase=start,
        receipt=start,
        requested=start + timedelta(days=3),
    )
    policies = tuple(Policy.model_validate_json(store.data_file(v)) for v in cpu.VERSIONS)
    return (order,), policies


def make_capture(prompts):
    return cpu.Capture(
        model="0.5B",
        weights_sha256=cpu.MODELS["0.5B"]["sha256"],
        plan_digest=cpu.plan_digest(focused=True),
        release_evidence=False,
        responses=tuple(
            cpu.Response(
                case_id=key[0],
                version=key[1],
                prompt_digest=digest(prompt),
                finish="stop",
                text='{"decision":"거절"}',
                input_tokens=10,
                output_tokens=4,
            )
            for key, prompt in prompts.items()
        ),
    )


@pytest.fixture
def record(sample):
    return probe.Probe(
        plan=probe.plan(),
        control=make_capture(return_trial.prompts(*sample)),
        omitted=make_capture(probe.prompts(*sample)),
    )


def test_demo_is_paired():
    assert len(ROWS) == 4
    assert {(r.order_id, r.version) for r in ROWS} == {
        (k, v) for k in ("DemoA", "DemoB") for v in cpu.VERSIONS
    }


def test_question_only(sample):
    (order,), policies = sample
    for p in policies:
        o = order.scenario()
        before = policy_focus.prompt(o, p)
        after = probe.omit_question(o, p)
        assert before.replace(o.question + "\n", "", 1) == after
        assert o.question not in after and o.id not in after
        assert policy_focus.project(o, p).quote in after
        assert probe.omit_question(o.model_copy(update={"question": "다른 문장"}), p) == after


def test_blank_question(sample):
    (order,), policies = sample
    with pytest.raises(ValueError):
        probe.omit_question(order.scenario().model_copy(update={"question": " "}), policies[0])


def test_two_arms(record, sample):
    control, omitted = probe.predict(record, *sample)
    assert control == omitted == {("DemoZ", v): ("거절", "검토") for v in cpu.VERSIONS}
    assert record.release_evidence is False


@pytest.mark.parametrize("field", ["control", "omitted"])
@pytest.mark.parametrize(
    "change",
    [
        "model",
        "weights_sha256",
        "plan_digest",
        "release_evidence",
        "reverse",
        "short",
        "case_id",
        "version",
        "prompt_digest",
        "swap",
    ],
)
def test_bind_arms(record, sample, field, change):
    arm = getattr(record, field)
    a, b = arm.responses
    if change in {"model", "weights_sha256", "plan_digest", "release_evidence"}:
        update = {change: True if change == "release_evidence" else "other"}
    elif change == "swap":
        other = record.control if field == "omitted" else record.omitted
        update = {"responses": other.responses}
    elif change in {"reverse", "short"}:
        update = {"responses": (b, a) if change == "reverse" else (a,)}
    else:
        update = {"responses": (a.model_copy(update={change: "changed"}), b)}
    modified = record.model_copy(update={field: arm.model_copy(update=update)})
    with pytest.raises(ValueError):
        probe.predict(modified, *sample)


@pytest.mark.parametrize("change", [{"plan": "bad"}, {"release_evidence": True}])
def test_outer_binding(record, sample, change):
    with pytest.raises(ValueError):
        probe.predict(record.model_copy(update=change), *sample)


@pytest.mark.parametrize(
    ("finish", "text"),
    [
        ("length", '{"decision":"승인"}'),
        ("error", ""),
        ("stop", "{}"),
        ("stop", '{"decision":"승인","decision":"거절"}'),
    ],
)
def test_keep_failures(record, sample, finish, text):
    a, b = record.omitted.responses
    broken = a.model_copy(update={"finish": finish, "text": text})
    arm = record.omitted.model_copy(update={"responses": (broken, b)})
    _, omitted = probe.predict(record.model_copy(update={"omitted": arm}), *sample)
    assert len(omitted) == 2
    assert omitted["DemoZ", "v7"] == (None, None)


def test_fixed_bytes_and_rejected_files(record, tmp_path, monkeypatch):
    path = tmp_path / "capture.json"
    monkeypatch.setattr(probe_inputs, "CAPTURE", digest(record.model_dump(mode="json")))
    path.write_text(record.model_dump_json())
    assert probe_inputs._read(path) == record
    link = tmp_path / "link"
    link.symlink_to(path)
    with pytest.raises(ValueError):
        probe_inputs._read(link)
    for content in ("{}", record.model_dump_json().replace("거절", "승인"), "x" * 2097153):
        path.write_text(content)
        with pytest.raises(ValueError):
            probe_inputs._read(path)


def test_existing_output(tmp_path):
    path = tmp_path / "capture.json"
    path.write_text("keep")
    with pytest.raises(ValueError):
        probe.collect(tmp_path, path, path, path)
    assert path.read_text() == "keep"


def test_labels_not_opened_for_wrong_coverage(sample, record, monkeypatch, tmp_path):
    monkeypatch.setattr(return_trial, "inputs", lambda *args: sample)
    monkeypatch.setattr(return_inputs, "_capture", lambda *args: record.control)
    monkeypatch.setattr(probe_inputs, "_read", lambda *args: record)
    monkeypatch.setattr(return_inputs, "_answers", lambda *args: pytest.fail("early key access"))
    with pytest.raises(ValueError, match="비교할 주문"):
        probe_inputs.load_trials(*([tmp_path] * 5))


@pytest.mark.parametrize("wrong_key", [False, True])
def test_end_to_end_order_and_label_binding(tmp_path, monkeypatch, sample, wrong_key):
    (template,), policies = sample
    orders = tuple(template.model_copy(update={"id": f"Public{i}"}) for i in range(48))
    original = make_capture(return_trial.prompts(orders, policies))
    omitted = make_capture(probe.prompts(orders, policies))
    assert probe.plan() == "11da88bc6195ac25067682cd2612b001ccd6090afe1d3f727307e3d8a53c5dcd"
    monkeypatch.setattr(return_trial, "inputs", lambda path: (orders, policies))
    monkeypatch.setattr(return_inputs, "CAPTURE", digest(original.model_dump(mode="json")))
    before = tmp_path / "original.json"
    before.write_text(original.model_dump_json())
    path = tmp_path / "return-probe-synthetic.json"
    events = []

    def generate(model, weights, prompts, *, focused):
        assert model == "0.5B" and focused
        events.append("generate")
        return make_capture(prompts)

    def answers(*args):
        events.append("labels")
        keys = {(o.id, p.version): "승인" for o in reversed(orders) for p in policies}
        if wrong_key:
            keys["Unrelated", "v7"] = keys.pop(("Public0", "v7"))
        return keys

    monkeypatch.setattr(cpu, "generate", generate)
    monkeypatch.setattr(return_inputs, "_answers", answers)
    probe.collect(tmp_path, before, tmp_path, path)
    assert events == ["generate", "generate"]
    capture = probe.Probe.model_validate_json(path.read_bytes())
    assert capture.control == original and capture.omitted == omitted
    monkeypatch.setattr(probe_inputs, "CAPTURE", digest(capture.model_dump(mode="json")))
    args = (tmp_path, tmp_path, tmp_path, before, path)
    if wrong_key:
        with pytest.raises(ValueError, match="정답표"):
            probe_inputs.load_trials(*args)
    else:
        rows = probe_inputs.load_trials(*args)
        assert [(r.order_id, r.version) for r in rows] == [
            (o.id, p.version) for o in orders for p in policies
        ]
        assert all((r.original, r.repeat, r.omitted) == ("거절",) * 3 for r in rows)
        assert all(r.expected == "승인" and r.facts.elapsed == 3 for r in rows)
    assert events == ["generate", "generate", "labels"]
