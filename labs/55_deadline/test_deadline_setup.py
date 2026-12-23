"""Public synthetic integration checks, independent of the learner and the private round."""

from datetime import datetime, timedelta
from itertools import product

import pytest
from deadline_demo import ROWS

from rule_replay import store
from rule_replay.experiments import deadline_inputs as inputs
from rule_replay.experiments import deadline_trial as trial
from rule_replay.experiments import policy_capture as cpu
from rule_replay.experiments import policy_focus, return_inputs, return_trial
from rule_replay.experiments.policy_focus import WindowFacts
from rule_replay.experiments.question_probe import audit_probe
from rule_replay.holdout.return_pool import Order
from rule_replay.models import KST, Policy
from rule_replay.policy.document import digest


@pytest.fixture
def sample():
    start = datetime(2027, 1, 10, 23, 30, tzinfo=KST)
    orders = tuple(
        Order(
            id=f"Public{i}",
            family=f"Training{i}",
            product=product,
            question="반품하고 싶어요.\n가능한가요?",
            purchase=start,
            receipt=start + timedelta(hours=1),
            requested=start + timedelta(days=days, hours=1),
        )
        for i, (product, days) in enumerate([("general", 6), ("fresh", 2)])
    )
    policies = tuple(Policy.model_validate_json(store.data_file(v)) for v in cpu.VERSIONS)
    return orders, policies


def fake(prompts, answer="거절"):
    return cpu.Capture(
        model="0.5B",
        weights_sha256=cpu.MODELS["0.5B"]["sha256"],
        plan_digest=cpu.plan_digest(focused=True),
        release_evidence=False,
        responses=tuple(
            cpu.Response(
                case_id=k[0],
                version=k[1],
                prompt_digest=digest(text),
                finish="stop",
                text='{"decision":"' + answer + '"}',
                input_tokens=12,
                output_tokens=5,
            )
            for k, text in prompts.items()
        ),
    )


@pytest.fixture
def record(sample):
    return trial.Capture(
        plan=trial.plan(),
        control=fake(return_trial.prompts(*sample)),
        assisted=fake(trial.prompts(*sample), "승인"),
    )


@pytest.mark.parametrize(
    ("elapsed", "limit", "op"),
    [
        (0, 1, "<"),
        (6, 7, "<"),
        (7, 7, "="),
        (8, 7, ">"),
        (9, 14, "<"),
        (14, 14, "="),
        (15, 14, ">"),
        (172799, 172800, "<"),
        (172800, 172800, "="),
        (172801, 172800, ">"),
    ],
)
def test_comparison_does_not_encode_boundary_or_applicability(elapsed, limit, op):
    for unit, inclusive, app in product(
        ("days", "seconds"), (True, False), ("confirmed", "uncertain")
    ):
        facts = WindowFacts(elapsed, limit, unit, inclusive, app)
        assert (
            trial.comparison(facts) == f"comparison: elapsed {op} limit ({elapsed} {op} {limit})"
        )


def test_only_the_last_line_changes(sample):
    orders, policies = sample
    before = return_trial.prompts(*sample)
    after = trial.prompts(*sample)
    assert tuple(before) == tuple(after)
    expected = ["7 = 7", "7 < 14", "172800 = 172800", "172800 = 172800"]
    for (o, p), relation in zip(product(orders, policies), expected, strict=True):
        key = (o.id, p.version)
        line = f"comparison: elapsed {relation.split()[1]} limit ({relation})"
        assert after[key] == before[key].removesuffix(trial.END) + "\n" + line + trial.END
        assert o.question in after[key] and o.id not in after[key]
        assert policy_focus.project(o.scenario(), p).quote in after[key]


def test_plan_and_adapter():
    assert trial.plan() == "d8986461e58f8672b78881767b24a7e1def863f3384b23888a428ee0136ce163"
    probes = tuple(row.as_probe() for row in ROWS)
    assert tuple(p.omitted for p in probes) == tuple(r.assisted for r in ROWS)
    assert audit_probe(probes).decision == "retest"


def test_arms_guarded_separately(sample, record):
    repeated, assisted = trial.predict(record, *sample)
    assert len(repeated) == len(assisted) == 4
    assert set(repeated.values()) == {("거절", "검토")}
    assert set(assisted.values()) == {("승인", "승인")}


@pytest.mark.parametrize("field", ["control", "assisted"])
@pytest.mark.parametrize(
    "change",
    [
        "swap",
        "reverse",
        "missing",
        "version",
        "case_id",
        "prompt_digest",
        "model",
        "weights_sha256",
        "plan_digest",
        "release_evidence",
    ],
)
def test_binding(sample, record, field, change):
    arm = getattr(record, field)
    first, *tail = arm.responses
    if change == "swap":
        modified = record.assisted if field == "control" else record.control
    else:
        if change == "reverse":
            update = {"responses": arm.responses[::-1]}
        elif change == "missing":
            update = {"responses": tuple(tail)}
        elif change in {"case_id", "version", "prompt_digest"}:
            update = {"responses": (first.model_copy(update={change: "changed"}), *tail)}
        else:
            update = {change: True if change == "release_evidence" else "other"}
        modified = arm.model_copy(update=update)
    with pytest.raises(ValueError):
        trial.predict(record.model_copy(update={field: modified}), *sample)


@pytest.mark.parametrize("update", [{"plan": "old"}, {"release_evidence": True}])
def test_reject_changed_plan(record, sample, update):
    with pytest.raises(ValueError):
        trial.predict(record.model_copy(update=update), *sample)


@pytest.mark.parametrize(
    ("finish", "text"),
    [
        ("length", '{"decision":"승인"}'),
        ("error", ""),
        ("stop", "{}"),
        ("stop", '{"decision":"거절","decision":"승인"}'),
    ],
)
def test_keep_incomplete_records(sample, record, finish, text):
    first, *tail = record.assisted.responses
    incomplete = first.model_copy(update={"finish": finish, "text": text})
    arm = record.assisted.model_copy(update={"responses": (incomplete, *tail)})
    _, result = trial.predict(record.model_copy(update={"assisted": arm}), *sample)
    assert len(result) == 4 and result["Public0", "v7"] == (None, None)


def test_private_record_is_pinned(record, monkeypatch, tmp_path):
    path = tmp_path / "record.json"
    path.write_text(record.model_dump_json())
    monkeypatch.setattr(inputs, "CAPTURE", digest(record.model_dump(mode="json")))
    assert inputs.read_capture(path) == record
    link = tmp_path / "other"
    link.symlink_to(path)
    with pytest.raises(ValueError):
        inputs.read_capture(link)
    for text in ("[]", record.model_dump_json().replace("승인", "거절"), "x" * 2097153):
        path.write_text(text)
        with pytest.raises(ValueError):
            inputs.read_capture(path)


def test_no_overwrite(tmp_path):
    path = tmp_path / "kept.json"
    path.write_text("keep")
    with pytest.raises(ValueError):
        trial.collect(tmp_path, path, path, path)
    assert path.read_text() == "keep"


def test_incomplete_round_cannot_open_labels(sample, record, monkeypatch, tmp_path):
    monkeypatch.setattr(return_trial, "inputs", lambda folder: sample)
    monkeypatch.setattr(return_inputs, "_capture", lambda path: record.control)
    monkeypatch.setattr(inputs, "read_capture", lambda path: record)
    monkeypatch.setattr(return_inputs, "_answers", lambda *args: pytest.fail("early label access"))
    with pytest.raises(ValueError, match="범위"):
        inputs.load_observations(*([tmp_path] * 5))


@pytest.mark.parametrize("fault", ["none", "labels", "response"])
def test_label_free_collection_and_verified_join(sample, monkeypatch, tmp_path, fault):
    source, policies = sample
    orders = tuple(source[i % 2].model_copy(update={"id": f"Demo{i}"}) for i in range(48))
    original = fake(return_trial.prompts(orders, policies))
    path = tmp_path / "original.json"
    path.write_text(original.model_dump_json())
    output = tmp_path / "candidate.json"
    monkeypatch.setattr(return_trial, "inputs", lambda folder: (orders, policies))
    monkeypatch.setattr(return_inputs, "CAPTURE", digest(original.model_dump(mode="json")))
    events = []

    def generate(model, weights, prompts, *, focused):
        assert model == "0.5B" and focused
        events.append("generate")
        return fake(prompts, "거절" if len(events) == 1 else "승인")

    def labels(*args):
        events.append("key")
        result = {(o.id, p.version): "승인" for o, p in product(reversed(orders), policies)}
        if fault == "labels":
            result["extra", "v7"] = result.pop(("Demo0", "v7"))
        return result

    monkeypatch.setattr(cpu, "generate", generate)
    monkeypatch.setattr(return_inputs, "_answers", labels)
    trial.collect(tmp_path, path, tmp_path, output)
    assert events == ["generate", "generate"]
    record = trial.Capture.model_validate_json(output.read_bytes())
    monkeypatch.setattr(inputs, "CAPTURE", digest(record.model_dump(mode="json")))
    paths = (tmp_path, tmp_path, tmp_path, path, output)
    if fault == "response":
        output.write_text(output.read_text().replace("승인", "거절"))
        with pytest.raises(ValueError):
            inputs.load_observations(*paths)
        assert "key" not in events
        return
    if fault == "labels":
        with pytest.raises(ValueError, match="정답표"):
            inputs.load_observations(*paths)
    else:
        rows = inputs.load_observations(*paths)
        assert [(r.order_id, r.version) for r in rows] == [
            (o.id, p.version) for o, p in product(orders, policies)
        ]
        assert all(
            (r.original, r.repeat, r.assisted, r.expected) == ("거절", "거절", "승인", "승인")
            for r in rows
        )
    assert events == ["generate", "generate", "key"]
