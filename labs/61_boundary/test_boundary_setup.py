"""Public checks for fixtures and capture integrity. No student solution required."""

import json
from dataclasses import replace
from datetime import timedelta

import pytest
from boundary_demo import control, demo, example

from rule_replay import store
from rule_replay.experiments import boundary_capture as capture
from rule_replay.experiments import boundary_plan as plan
from rule_replay.experiments import boundary_trial as trial
from rule_replay.experiments.boundary_inputs import validate_batch, validate_pair
from rule_replay.experiments.policy_focus import project


def test_predeclared_cohort():
    record = plan.verify()
    assert record["history"] == 489 and record["profiles"] == 463
    assert record["pairs"] == 16 and record["novel"] == 32
    assert record["release_evidence"] is False
    assert len({o.question for o in plan.orders()}) == 16
    assert len({project(o.scenario(), plan.policy()).facts for o in plan.orders()}) == 32


@pytest.mark.parametrize("index", range(16))
def test_symmetric_pair(index):
    inside, outside = plan.orders()[2 * index : 2 * index + 2]
    assert inside.model_copy(update={"id": outside.id, "requested": outside.requested}) == outside
    deadline = inside.receipt + timedelta(hours=48)
    assert (
        deadline - inside.requested
        == outside.requested - deadline
        == timedelta(seconds=plan.DESIGN[index][0])
    )
    assert inside.id != outside.id


def test_captured_trace_keys_and_prompt_order():
    first, extra = capture.validate(trial.capture())
    assert len(first) == 32
    assert tuple(first) == tuple(capture.prompts())
    assert tuple(extra) == tuple(capture.retries(first))
    assert all(k[1] == "v8" for k in first)
    assert len(trial.replay()) == 32
    validate_batch(trial.replay()[::-1])


@pytest.mark.parametrize(
    "fault",
    [
        "plan",
        "model",
        "weights_sha256",
        "plan_digest",
        "order",
        "prompt_digest",
        "missing",
        "extra",
        "retry",
        "approval",
    ],
)
def test_reject_mismatched_evidence(fault):
    item = trial.capture()
    part = item.original
    if fault == "plan":
        item = item.model_copy(update={"plan": "wrong"})
    elif fault in ("model", "weights_sha256", "plan_digest"):
        part = part.model_copy(update={fault: "other"})
    elif fault == "retry":
        item = item.model_copy(update={"retry": None if item.retry else part})
    elif fault == "approval":
        part = part.model_copy(update={"release_evidence": True})
    else:
        rows = part.responses
        if fault == "order":
            rows = rows[::-1]
        elif fault == "prompt_digest":
            rows = (rows[0].model_copy(update={"prompt_digest": "wrong"}), *rows[1:])
        elif fault == "missing":
            rows = rows[1:]
        else:
            rows = rows + rows[:1]
        part = part.model_copy(update={"responses": rows})
    with pytest.raises(ValueError):
        capture.validate(item.model_copy(update={"original": part}))


@pytest.mark.parametrize("record", [plan.RECORD, trial.RECORD])
def test_pinned_records(monkeypatch, record):
    data = json.loads(store.data_file(record))
    data["release_evidence"] = True
    monkeypatch.setattr(store, "data_file", lambda _: json.dumps(data))
    with pytest.raises(ValueError):
        (plan.verify if record == plan.RECORD else trial.capture)()


def test_valid_inputs_keep_bad_proposals():
    validate_batch(demo())
    validate_pair(example(outside="승인", inside=None))
    validate_pair(control(conflict=None))


@pytest.mark.parametrize(
    "bad",
    [
        None,
        (),
        list(demo()),
        demo()[:1],
        demo()[1:],
        demo() + demo(),
        (
            example(),
            replace(
                control(),
                inside=replace(
                    control().inside, trace=replace(control().inside.trace, binding="a" * 64)
                ),
            ),
        ),
    ],
)
def test_reject_partial_or_duplicate_pairs(bad):
    with pytest.raises(ValueError):
        validate_batch(bad)


@pytest.mark.parametrize(
    "bad",
    [
        None,
        replace(example(), arm="unknown"),
        replace(example(), margin=True),
        replace(example(), margin=0),
        replace(control(), margin=40),
        replace(example(), inside=None),
        replace(example(), conflict="검토"),
        replace(example(), arm="injected"),
        replace(example(), inside=replace(example().inside, candidate="미정")),
        replace(
            example(),
            outside=replace(
                example().outside,
                trace=replace(example().outside.trace, binding=example().inside.trace.binding),
            ),
        ),
    ],
)
def test_reject_malformed_pair(bad):
    with pytest.raises(ValueError):
        validate_pair(bad)
