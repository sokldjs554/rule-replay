"""Replay the same public scenarios twice. Only the observed arm consumes model responses."""

import json
from dataclasses import replace

from rule_replay import store
from rule_replay.experiments import (
    boundary_capture,
    boundary_plan,
    corroboration,
    corroboration_trial,
    policy_focus,
)
from rule_replay.experiments.boundary_inputs import Attempt, Pair, validate_batch, validate_pair
from rule_replay.experiments.retry_inputs import Request
from rule_replay.holdout.return_key import _unique
from rule_replay.policy.document import digest

RECORD = "boundary-capture-61"
FINGERPRINT = "1302b07578a84fa2a6da702eeea826683b80c9325e61266e076f442cfa1b0bae"


def capture() -> boundary_capture.Capture:
    data = json.loads(store.data_file(RECORD), object_pairs_hook=_unique)
    if digest(data) != FINGERPRINT:
        raise ValueError("고정 응답 지문이 다릅니다.")
    return boundary_capture.Capture.model_validate(data)


def replay() -> tuple[Pair, ...]:
    raw, extra = boundary_capture.validate(capture())
    result = _pairs(raw, extra, inject=True)
    validate_batch(result)
    return result


def observed_pairs(raw, extra) -> tuple[Pair, ...]:
    """Replay validated outputs on the shared pipeline, with no manufactured replies."""
    result = _pairs(raw, extra, inject=False)
    for pair in result:
        validate_pair(pair)
    return result


def _pairs(raw, extra, *, inject: bool) -> tuple[Pair, ...]:
    orders = boundary_plan.orders()
    policy = boundary_plan.policy()
    rows = []

    def run(order, original, reply):
        facts = policy_focus.project(order.scenario(), policy).facts
        request = Request(order.id, policy.version, facts, original, reply, 0, 0)
        trace, source = corroboration_trial.pair(order, policy, request)
        return Attempt(trace, corroboration.propose(trace, source).outcome), source

    def observed(order):
        key = order.id, policy.version
        return run(order, raw[key], extra.get(key))[0]

    for (margin, _), early, late in zip(
        boundary_plan.DESIGN, orders[::2], orders[1::2], strict=True
    ):
        rows.append(Pair(margin, "observed", observed(early), observed(late)))
        if not inject:
            continue
        inside, source = run(early, "거절", "거절")
        outside, _ = run(late, "승인", None)
        # The binding still matches. Only the authoritative request time now conflicts.
        changed = replace(source, requested=late.requested)
        conflict = corroboration.propose(inside.trace, changed).outcome
        rows.append(Pair(margin, "injected", inside, outside, conflict))
    return tuple(rows)
