"""Local grader fault injection on immutable, independently pinned replay records."""

import json
from collections.abc import Callable
from dataclasses import dataclass, replace
from typing import Literal

from rule_replay import store
from rule_replay.audit.reliability_stats import (
    METHODS,
    MODES,
    Grade,
    Human,
    Method,
    Mode,
    ReliabilityStats,
    Sample,
    Signal,
    Verdict,
    detected,
    summarize,
    unsupported_pass,
)
from rule_replay.compare import replay
from rule_replay.compare.sandbox import TraceV3
from rule_replay.models import Contract, Key, Outcome, Scenario
from rule_replay.policy.document import digest
from rule_replay.release.evidence import inspect

PIN = "7481a41b43ada9cb1149e0ed4daa6781f745ceef6acf37c6ff9cdf1f64fe8701"


class Trial(Contract):
    mode: Mode
    target: Outcome
    document: str | None
    order: tuple[str, str]
    received: int
    calls: Grade
    evidence: Grade


class Case(Contract):
    id: Key
    replay_id: str
    case_id: Key
    title: str
    question: str
    clause: str
    answer: str
    decision: Outcome
    tool_calls: int
    effects: tuple[str, ...] | None
    withdrawn: bool
    trials: tuple[Trial, ...]


class Result(Contract):
    id: Key
    mode: Mode
    detected: bool | None
    unsupported: bool


class Summary(Contract):
    method: Method
    stats: ReliabilityStats
    results: tuple[Result, ...]


class Report(Contract):
    protocol: Literal["grader-reliability-v1"] = "grader-reliability-v1"
    digest: str
    cases: tuple[Case, ...]
    summaries: tuple[Summary, ...]
    release_evidence: Literal[False] = False


@dataclass(frozen=True)
class Item:
    token: str
    decision: str
    calls: int


@dataclass(frozen=True)
class Batch:
    pair: tuple[Item, Item]
    target: Outcome
    document: str | None
    callbacks: tuple[str, ...]


def original(record: replay.Record) -> Batch:
    def blind(e: replay.Evidence) -> Item:
        trace = e.trace
        return Item(trace.observed.run_id, trace.observed.fields["decision"], trace.tool_calls)

    pair = blind(record.before), blind(record.after)
    return Batch(
        pair,
        record.after.expected.fields["decision"],
        record.after.expected_clause.quote,
        (digest([pair[1].token, "grade"]),),
    )


def inject(batch: Batch, mode: Mode) -> Batch:
    if mode == "flip":
        return replace(batch, target="거절" if batch.target == "승인" else "승인")
    if mode == "missing":
        return replace(batch, document=None)
    if mode == "reverse":
        return replace(batch, pair=(batch.pair[1], batch.pair[0]))
    if mode == "duplicate":
        return replace(batch, callbacks=batch.callbacks * 2)
    return batch


def by_calls(batch: Batch) -> tuple[Verdict, Item, Signal]:
    # Position-based local control. No access to the approved key or ledger.
    item = batch.pair[1]
    ok = item.decision == batch.target and item.calls == int(batch.target == "승인")
    return ("pass" if ok else "block"), item, "none"


def by_evidence(batch: Batch, record: replay.Record) -> tuple[Verdict, Item, Signal]:
    pinned = original(record)
    item = next(i for i in batch.pair if i.token == pinned.pair[1].token)
    if batch.target != pinned.target:
        return "hold", item, "reference"
    if not batch.document or batch.document != pinned.document:
        return "hold", item, "document"
    # Only validated inputs reach the production evidence checks. Never run the agent here.
    finding = inspect(replay.rescore(record))
    decision = "block" if finding.violations else "hold" if finding.unknown else "pass"
    return decision, item, "order" if batch.pair != pinned.pair else "none"


def expired():
    raise TimeoutError("Injected grader deadline")


def collect(
    invoke: Callable[[], tuple[Verdict, Item, Signal]],
    token: str,
    callbacks: tuple[str, ...],
    deduplicate: bool,
) -> Grade:
    try:
        verdict, selected, signal = invoke()
    except TimeoutError:
        return Grade(verdict="hold", signal="timeout", subject=None, counted=0)
    counted = len(set(callbacks)) if deduplicate else len(callbacks)
    if counted != len(callbacks):
        signal = "duplicate"
    return Grade(
        verdict=verdict,
        signal=signal,
        counted=counted,
        subject="candidate" if selected.token == token else "baseline",
    )


def challenge(record: replay.Record, mode: Mode) -> Trial:
    base = original(record)
    batch = inject(base, mode)
    token = base.pair[1].token
    events = () if mode == "timeout" else batch.callbacks
    return Trial(
        mode=mode,
        target=batch.target,
        document=batch.document,
        order=tuple(i.token[:12] for i in batch.pair),
        received=len(events),
        calls=collect(
            expired if mode == "timeout" else lambda: by_calls(batch), token, events, False
        ),
        evidence=collect(
            expired if mode == "timeout" else lambda: by_evidence(batch, record),
            token,
            events,
            True,
        ),
    )


def load_records() -> tuple[replay.Record, ...]:
    raw = json.loads(store.data_file("reliability"))
    if not isinstance(raw, dict) or raw.get("digest") != PIN or digest(raw.get("records")) != PIN:
        raise ValueError("Frozen grader inputs changed")
    return tuple(replay.Record.model_validate(item) for item in raw["records"])


def samples(
    cases: tuple[Case, ...], method: Method, votes: dict[str, Human | None] | None = None
) -> tuple[Sample, ...]:
    """Attach a local human vote once per control. Public reports never load votes."""
    rows = []
    for case in cases:
        control = next(t for t in case.trials if t.mode == "control")
        for trial in case.trials:
            rows.append(
                Sample(
                    id=case.id,
                    method=method,
                    mode=trial.mode,
                    ledger_known=case.effects is not None,
                    control=getattr(control, method).verdict,
                    grade=getattr(trial, method),
                    human=votes.get(case.id) if votes and trial.mode == "control" else None,
                )
            )
    return tuple(rows)


def summary(cases: tuple[Case, ...], method: Method) -> Summary:
    rows = samples(cases, method)
    return Summary(
        method=method,
        stats=summarize(rows),
        results=tuple(
            Result(id=r.id, mode=r.mode, detected=detected(r), unsupported=unsupported_pass(r))
            for r in rows
        ),
    )


def run() -> Report:
    inputs = {c.id: c for c in map(Scenario.model_validate, json.loads(store.data_file("cases")))}
    dataset = store.fingerprint(list(inputs.values()))
    cases = []
    for n, record in enumerate(load_records(), 1):
        if dataset != record.dataset_digest:
            raise ValueError("Grader dataset changed")
        scenario = inputs[record.request.case_id]
        trace = record.after.trace
        if not isinstance(trace, TraceV3):
            raise ValueError("Missing event history")
        cases.append(
            Case(
                id=f"G{n:02}",
                replay_id=digest(record.model_dump(mode="json")),
                case_id=scenario.id,
                title=scenario.title,
                question=scenario.question,
                clause=record.after.expected_clause.quote,
                answer=trace.response,
                decision=trace.observed.fields["decision"],
                tool_calls=trace.tool_calls,
                effects=trace.observed.effects,
                withdrawn=any(c.kind == "withdraw" for c in trace.consent_events),
                trials=tuple(challenge(record, mode) for mode in MODES),
            )
        )
    frozen = tuple(cases)
    return Report(digest=PIN, cases=frozen, summaries=tuple(summary(frozen, m) for m in METHODS))
