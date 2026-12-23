"""Use a synthetic trace with one legitimate retry. Never read private review files."""

import json
from datetime import datetime, timedelta

import pytest

from rule_replay import store
from rule_replay.experiments import deadline_trial, policy_focus
from rule_replay.experiments import independent_retry as replay
from rule_replay.experiments import policy_capture as cpu
from rule_replay.holdout import retry_protocol, return_key, return_pool
from rule_replay.models import KST, Policy
from rule_replay.policy.document import digest


@pytest.fixture
def trial():
    t = datetime(2027, 2, 1, tzinfo=KST)
    order = return_pool.Order(
        id="Mock01",
        family="TestFamily",
        product="general",
        question="검증용 합성 주문입니다",
        purchase=t,
        receipt=t,
        requested=t + timedelta(days=11),
    )
    batch = return_key.Batch("demo", (order,), return_key.RETRY_PROTOCOL)

    def capture(version, phase, decision):
        policy = Policy.model_validate_json(store.data_file(version))
        prompt = policy_focus.prompt if phase == "original" else deadline_trial.prompt
        reply = cpu.Response(
            case_id=order.id,
            version=version,
            prompt_digest=digest(prompt(order.scenario(), policy)),
            finish="stop",
            text=json.dumps(dict(decision=decision)),
            input_tokens=10,
            output_tokens=3,
        )
        result = cpu.Capture(
            model="0.5B",
            weights_sha256=cpu.MODELS["0.5B"]["sha256"],
            plan_digest=cpu.plan_digest(focused=True),
            release_evidence=False,
            responses=(reply,),
        )
        return dict(phase=phase, capture=result.model_dump(mode="json"))

    lines = [
        dict(protocol=retry_protocol.LOCK, freeze="demo", release_evidence=False),
        capture("v7", "original", "거절"),
        dict(phase="decision", key=[order.id, "v7"], called=False, shadow="거절"),
        capture("v8", "original", "거절"),
        capture("v8", "retry", "승인"),
        dict(phase="decision", key=[order.id, "v8"], called=True, shadow="승인"),
        dict(phase="end", orders=1, calls=3),
    ]
    record = dict(
        freeze="demo",
        usage={
            phase: dict(calls=n, inputs=10 * n, outputs=3 * n, unparsed=0, unknown_tokens=0)
            for phase, n in (("original", 2), ("retry", 1))
        },
    )
    return batch, lines, record


def test_single_retry(trial):
    batch, lines, record = trial
    rows = replay._requests(batch, iter(lines), record)
    assert [(r.version, r.original, r.assisted) for r in rows] == [
        ("v7", "거절", None),
        ("v8", "거절", "승인"),
    ]


@pytest.mark.parametrize(
    "mutation",
    [
        "order",
        "phase",
        "prompt",
        "model",
        "plan",
        "weights",
        "decision",
        "extra",
        "usage",
        "freeze",
        "count",
    ],
)
def test_reject_altered_trace(trial, mutation):
    batch, lines, record = trial
    arm = lines[4]["capture"]
    if mutation == "order":
        lines[1], lines[3] = lines[3], lines[1]
    elif mutation == "phase":
        lines[4]["phase"] = "original"
    elif mutation == "prompt":
        arm["responses"][0]["prompt_digest"] = "bad"
    elif mutation == "model":
        arm["model"] = "1.5B"
    elif mutation == "plan":
        arm["plan_digest"] = "bad"
    elif mutation == "weights":
        arm["weights_sha256"] = "bad"
    elif mutation == "decision":
        lines[5]["shadow"] = "거절"
    elif mutation == "extra":
        lines.append(lines[4])
    elif mutation == "usage":
        arm["responses"][0]["input_tokens"] += 1
    elif mutation == "freeze":
        lines[0]["freeze"] = "bad"
    elif mutation == "count":
        lines[-1]["calls"] = 2
    with pytest.raises(ValueError):
        replay._requests(batch, iter(lines), record)
