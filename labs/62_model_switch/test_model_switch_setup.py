"""CI checks the frozen inputs and fixtures before the learner implements scoring."""

import json
from dataclasses import replace

import pytest
from switch_demo import demo, pair

from rule_replay import store
from rule_replay.experiments import (
    boundary_capture,
    boundary_plan,
    boundary_trial,
    switch_capture,
    switch_trial,
)
from rule_replay.experiments.switch_inputs import Match, validate_matches


def test_same_original_inputs_but_independent_retry_selection():
    a, b = boundary_trial.capture(), switch_trial.capture()
    assert a.original.model == "0.5B" and b.original.model == "1.5B"
    for x, y in zip(a.original.responses, b.original.responses, strict=True):
        assert (x.case_id, x.version, x.prompt_digest) == (y.case_id, y.version, y.prompt_digest)
    for run, validate, usage in (
        (a, boundary_capture.validate, (1, 7191, 198)),
        (b, switch_capture.validate, (10, 9325, 252)),
    ):
        first, extra = validate(run)
        assert len(first) == 32
        assert tuple(first) == tuple(boundary_capture.prompts())
        assert tuple(extra) == tuple(boundary_capture.retries(first))
        assert run.release_evidence is False
        assert None not in first.values() and None not in extra.values()
        responses = run.original.responses + run.retry.responses
        assert (
            len(extra),
            sum(r.input_tokens for r in responses),
            sum(r.output_tokens for r in responses),
        ) == usage
        for part in (run.original, run.retry):
            if part is not None:
                assert part.release_evidence is False
                assert all(
                    r.finish == "stop" and r.input_tokens > 0 and r.output_tokens > 0
                    for r in part.responses
                )
    assert switch_capture.protocol()["release_evidence"] is False


@pytest.fixture(scope="module")
def records():
    return switch_trial.replay()


def test_complete_observed_cohort(records):
    validate_matches(records[::-1])
    assert len(records) == 16
    assert tuple(row.reference for row in records) == tuple(
        p for p in boundary_trial.replay() if p.arm == "observed"
    )


@pytest.mark.parametrize("index", range(16))
def test_record_correspondence(records, index):
    row = records[index]
    assert row.reference.margin == row.challenger.margin == boundary_plan.DESIGN[index][0]
    for p, run, validate in (
        (row.reference, boundary_trial.capture(), boundary_capture.validate),
        (row.challenger, switch_trial.capture(), switch_capture.validate),
    ):
        raw, retries = validate(run)
        assert p.arm == "observed" and p.conflict is None
        for n, attempt in enumerate((p.inside, p.outside)):
            key = (boundary_plan.orders()[index * 2 + n].id, "v8")
            assert attempt.trace.original == raw[key]
            assert attempt.trace.called == (key in retries)
            assert attempt.trace.reply == retries.get(key)


@pytest.mark.parametrize(
    "fault",
    [
        "model",
        "plan",
        "weights_sha256",
        "plan_digest",
        "release_evidence",
        "order",
        "missing",
        "duplicate",
        "prompt",
        "retry",
        "outer",
    ],
)
def test_reject_mixed_model_evidence(fault):
    run = switch_trial.capture()
    part = run.original
    rows = part.responses
    if fault == "plan":
        run = run.model_copy(update={"plan": boundary_trial.capture().plan})
    elif fault == "retry":
        run = run.model_copy(update={"retry": None if run.retry else part})
    elif fault == "outer":
        run = run.model_copy(update={"release_evidence": True})
    elif fault in ("model", "weights_sha256", "plan_digest", "release_evidence"):
        part = part.model_copy(update={fault: True if fault == "release_evidence" else "0.5B"})
    else:
        damaged = {
            "order": rows[::-1],
            "missing": rows[1:],
            "duplicate": rows[:1] + rows,
            "prompt": (rows[0].model_copy(update={"prompt_digest": "bad"}), *rows[1:]),
        }
        part = part.model_copy(update={"responses": damaged[fault]})
    with pytest.raises(ValueError):
        switch_capture.validate(run.model_copy(update={"original": part}))


@pytest.mark.parametrize("module", [boundary_trial, switch_trial])
def test_reject_changed_output(monkeypatch, module):
    original = store.data_file
    data = json.loads(original(module.RECORD))
    data["original"]["responses"][0]["text"] = "{}"
    monkeypatch.setattr(
        store,
        "data_file",
        lambda name: json.dumps(data) if name == module.RECORD else original(name),
    )
    with pytest.raises(ValueError):
        switch_trial.replay()


def test_retry_prompt_drift_breaks_lock(monkeypatch):
    monkeypatch.setattr(switch_capture.deadline_trial, "prompt", lambda *args: "different")
    with pytest.raises(ValueError):
        switch_capture.verify()


def test_error_paths_are_inputs():
    validate_matches(demo())
    validate_matches((Match(pair(), pair(early=None, final_in=None, final_out="승인")),))
    with pytest.raises(ValueError):
        pair(early="승인", retry="승인")


def invalid_rows():
    a = pair()
    b = pair(90)
    changed = replace(
        b, inside=replace(b.inside, trace=replace(b.inside.trace, binding=a.outside.trace.binding))
    )
    injected = replace(
        pair(early="거절", retry="거절", late="승인"), arm="injected", conflict="검토"
    )
    return (
        None,
        (),
        list(demo()),
        (a,),
        demo() * 2,
        (Match(a, b),),
        (Match(a, injected),),
        (Match(injected, a),),
        (
            Match(
                a,
                replace(
                    a, inside=replace(a.inside, trace=replace(a.inside.trace, binding="e" * 64))
                ),
            ),
        ),
        (Match(a, a), Match(changed, changed)),
        (
            Match(
                a,
                replace(
                    a, outside=replace(a.outside, trace=replace(a.outside.trace, called=True))
                ),
            ),
        ),
    )


@pytest.mark.parametrize("rows", invalid_rows())
def test_invalid_alignment(rows):
    with pytest.raises(ValueError):
        validate_matches(rows)
