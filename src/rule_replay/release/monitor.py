"""Sandbox-only recorded routing. Each server-timed batch is a synthetic sampling window."""

import math
from time import perf_counter_ns
from typing import Literal

from rule_replay import store
from rule_replay.compare import replay, sandbox
from rule_replay.models import Contract
from rule_replay.policy.document import digest

Mode = Literal["normal", "errors", "critical", "gap"]
PERIOD = 300
MIN_WINDOWS = 6
MIN_CANDIDATES = 200


class Metrics(Contract):
    count: int
    errors: int
    resolved: int
    p95_ns: int


class Window(Contract):
    percent: int
    mode: Mode
    candidate: Metrics | None
    baseline: Metrics | None
    degraded: bool
    critical: bool
    slot: int


def recorded_bucket(conversation):
    # The frozen rollout datasets were captured under the original sandbox.
    return int(digest([store.PROJECT, conversation]), 16) % 100


def bucket(conversation):
    return int(digest([store.project_id(), conversation]), 16) % 100


def serve(conversation, percent, arms, replay_id):
    """Route a conversation and materialize the same response as the sandbox probe."""
    arm = int(bucket(conversation) < percent)
    trace = arms[arm].trace
    return arm, {"version": trace.version, "response": trace.response, "replay_id": replay_id}


def summarize(latencies, errors, resolved):
    if not latencies:
        return None
    return Metrics(
        count=len(latencies),
        errors=errors,
        resolved=resolved,
        p95_ns=sorted(latencies)[math.ceil(len(latencies) * 0.95) - 1],
    )


def degraded(base, canary):
    if not base or not canary:
        return False
    # Compare integer counts at the exact 2 percentage point and 1.5x boundaries.
    return (
        100 * (canary.errors * base.count - base.errors * canary.count)
        > 2 * base.count * canary.count
        or 2 * canary.p95_ns > 3 * base.p95_ns
    )


def sample(conn, key, proof, percent, mode, slot, prior):
    if mode == "gap":
        return Window(
            percent=percent,
            mode=mode,
            slot=slot,
            candidate=None,
            baseline=None,
            degraded=False,
            critical=False,
        )
    item = next(f for f in proof.findings if f.case_id == "R10")
    record = replay.read(conn, item.replay_id).record
    arms = [record.before, record.after]
    if mode == "critical":
        ws = store.workspace(conn)
        case = next(c for c in ws.cases if c.id == "R10")
        broken = sandbox.simulate(case, ws.comparison.after, "missing")
        arms[1] = record.after.model_copy(update={"trace": broken})
    outcomes = [replay.ticket_outcome("R10", a).status for a in arms]
    latencies = [[], []]
    errors = [0, 0]
    resolved = [0, 0]
    critical = False
    for i in range(1200):
        conversation = f"{key}-{percent}-{slot}-{i}"
        start = perf_counter_ns()
        arm, response = serve(conversation, percent, arms, item.replay_id)
        latencies[arm].append(perf_counter_ns() - start)
        trace = arms[arm].trace
        failure = bool(arm and mode == "errors" and len(latencies[arm]) % 5 == 1)
        if failure:
            errors[arm] += 1
        else:
            expected = arms[arm].expected
            if (
                response["version"] != ("v8" if arm else "v7")
                or trace.observed.fields != expected.fields
                or trace.observed.effects != expected.effects
                or outcomes[arm] not in {"resolved", "denied"}
            ):
                critical = True
            else:
                resolved[arm] += 1
        if critical:
            break
    baseline, candidate = [summarize(latencies[i], errors[i], resolved[i]) for i in (0, 1)]
    if percent == 100:
        baseline = prior
    return Window(
        percent=percent,
        mode=mode,
        candidate=candidate,
        baseline=baseline,
        critical=critical,
        degraded=degraded(baseline, candidate),
        slot=slot,
    )
