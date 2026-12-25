"""Replay first responses against a query-only SQLite sandbox. No inference or order writes."""

import sqlite3
from collections.abc import Callable, Iterator
from contextlib import closing, contextmanager
from dataclasses import dataclass, replace
from datetime import timedelta

from pydantic import TypeAdapter

from rule_replay.experiments import (
    boundary_plan,
    boundary_trial,
    corroboration_trial,
    switch_trial,
)
from rule_replay.experiments.preflight_inputs import (
    FAULTS,
    Control,
    Fault,
    First,
    Model,
    Router,
    Run,
    Snapshot,
    Trial,
    Usage,
    validate_first,
    validate_run,
    validate_snapshot,
    validate_trials,
)
from rule_replay.experiments.retry_inputs import Request
from rule_replay.models import Outcome
from rule_replay.policy.document import digest

_CODEC = TypeAdapter(Snapshot)


@dataclass(frozen=True)
class Case:
    first: First
    snapshot: Snapshot
    baseline: Outcome
    expected: Outcome
    retry: Usage | None


def cases(model: Model) -> tuple[Case, ...]:
    """Only the two pinned runs from lab 62 are accepted, with no extra model controls."""
    if model not in ("0.5B", "1.5B"):
        raise ValueError("고정한 모델을 선택하세요.")
    matches = switch_trial.replay()
    capture = boundary_trial.capture() if model == "0.5B" else switch_trial.capture()
    policy = boundary_plan.policy()
    if capture.original.model != model or capture.retry is None or capture.retry.model != model:
        raise ValueError("실습 62의 고정 응답이 필요합니다.")
    usage = {}
    for response in capture.retry.responses:
        if response.finish != "stop" or not response.input_tokens or not response.output_tokens:
            raise ValueError("재질의 토큰 기록이 누락됐습니다.")
        usage[response.case_id] = Usage(response.input_tokens, response.output_tokens)
    orders = boundary_plan.orders()
    result = []
    for i, row in enumerate(matches):
        pair = row.reference if model == "0.5B" else row.challenger
        for j, (attempt, expected) in enumerate(((pair.inside, "승인"), (pair.outside, "거절"))):
            order = orders[2 * i + j]
            trace = attempt.trace
            # Reuse the frozen binding and verify the old trace, without exposing it to the router.
            request = Request(
                order.id, policy.version, trace.facts, trace.original, trace.reply, 0, 0
            )
            replayed, source = corroboration_trial.pair(order, policy, request)
            tokens = usage.pop(order.id, None)
            if (
                replayed != trace
                or trace.called != (tokens is not None)
                or attempt.candidate is None
            ):
                raise ValueError("주문과 기존 응답이 연결되지 않습니다.")
            first = First(trace.binding, 1, trace.facts, trace.original)
            result.append(
                Case(first, Snapshot(source, 1, False), attempt.candidate, expected, tokens)
            )
    if len(result) != 32 or usage:
        raise ValueError("주문 또는 재질의가 누락됐습니다.")
    return tuple(result)


def variant(snapshot: Snapshot, fault: Fault | None) -> Snapshot | None:
    """Perturb a single ledger property, preserving the original request."""
    if fault is None:
        return snapshot
    if fault in ("absent", "timeout"):
        return None
    if fault == "advanced":
        return replace(snapshot, revision=snapshot.revision + 1)
    if fault == "duplicate":
        return replace(snapshot, return_open=True)
    source = snapshot.source
    if fault == "swapped":
        source = replace(source, binding=digest(["other", source.binding]))
    elif fault == "uncertain":
        source = replace(
            source,
            effective_from=source.purchase.date() + timedelta(days=1),
            transition="unspecified",
        )
    elif fault == "drift":
        source = replace(source, requested=source.requested - timedelta(seconds=1))
    elif fault == "late":
        source = replace(
            source, requested=source.receipt + timedelta(seconds=boundary_plan.LIMIT + 1)
        )
    else:
        raise ValueError("알 수 없는 대조 조건입니다.")
    return replace(snapshot, source=source)


@contextmanager
def ledger(batch: tuple[Case, ...]) -> Iterator[sqlite3.Connection]:
    """Create a temporary synthetic ledger, then prohibit writes before replay."""
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute(
            "CREATE TABLE orders (binding TEXT, scenario TEXT, snapshot BLOB, PRIMARY KEY(binding, scenario))"
        )
        for case in batch:
            faults = (None, *FAULTS) if case.retry else (None,)
            for fault in faults:
                item = variant(case.snapshot, fault)
                if item is not None:
                    validate_snapshot(item)
                    db.execute(
                        "INSERT INTO orders VALUES (?,?,?)",
                        (case.first.binding, fault or "clean", _CODEC.dump_json(item)),
                    )
        db.commit()
        db.execute("PRAGMA query_only=ON")
        yield db


def lookup(db: sqlite3.Connection, binding: str, fault: Fault | None) -> Snapshot | None:
    if fault == "timeout":
        raise TimeoutError("원장 조회 시간 초과")
    row = db.execute(
        "SELECT snapshot FROM orders WHERE binding=? AND scenario=?", (binding, fault or "clean")
    ).fetchone()
    return None if row is None else _CODEC.validate_json(row[0])


def execute(rule: Router, first: First, fetch: Callable[[], Snapshot | None]) -> Run:
    """Count attempted reads, even when the read times out or the rule catches an error."""
    calls = 0
    closed = False

    def read():
        nonlocal calls
        calls += 1
        if closed or calls > 1:
            raise ValueError("요청 처리 중 최대 한 번만 조회할 수 있습니다.")
        return fetch()

    validate_first(first, read)
    try:
        decision = rule(first, read)
    finally:
        closed = True
    if calls > 1:
        raise ValueError("중복 조회를 확인하세요.")
    result = Run(decision, calls)
    validate_run(result)
    return result


def replay(model: Model, rule: Router) -> tuple[Trial, ...]:
    return tuple(row for _, row in replay_details(model, rule))


def replay_details(model: Model, rule: Router) -> tuple[tuple[Case, Trial], ...]:
    """Retain the case associated with each result for the public projection."""
    batch = cases(model)
    with ledger(batch) as db:

        def run(first: First, fault: Fault | None = None):
            return execute(rule, first, lambda: lookup(db, first.binding, fault))

        # Finish every clean case first. The router receives neither retry data nor labels.
        observed = [run(c.first) for c in batch]
        controls = [
            tuple(Control(f, run(c.first, f)) for f in FAULTS) if c.retry else () for c in batch
        ]
    rows = tuple(
        Trial(model, c.first.binding, c.expected, c.baseline, c.retry, item, checks)
        for c, item, checks in zip(batch, observed, controls, strict=True)
    )
    validate_trials(rows)
    return tuple(zip(batch, rows, strict=True))
