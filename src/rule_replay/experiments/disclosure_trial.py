"""Capture two delivery attempts and an independent readback from the lab 69 replay."""

from dataclasses import dataclass, replace

from rule_replay.experiments import (
    recovery_gate_report,
    recovery_gate_trial,
    write_audit_report,
    write_audit_trial,
)
from rule_replay.experiments.disclosure_inputs import (
    Audit,
    Summary,
    Trace,
    snapshot,
    validate_trace,
)
from rule_replay.experiments.handoff_inputs import Event, Ticket
from rule_replay.experiments.preflight_inputs import Model
from rule_replay.experiments.reconcile_pg import Postgres
from rule_replay.experiments.recovery_gate_inputs import Assessment
from rule_replay.policy.document import digest
from rule_replay.release.gate import Check

# Fixed expectations for the injected copies only. Never infer labels from candidate output.
CLEAN = Audit(3, 0, "ok", "clean")
SCHEMA = Audit(3, 1, "violation", "schema")
VALUE = Audit(3, 1, "violation", "value")
CONTROLS = {
    "clean": CLEAN,
    "reordered": CLEAN,
    "extra-first": SCHEMA,
    "key-retry": VALUE,
    "cross-stored": VALUE,
    "duplicate-retry": SCHEMA,
    "bool-first": VALUE,
    "extra-stored": SCHEMA,
    "missing-retry": Audit(2, 0, "unknown", "incomplete"),
    "missing-field": Audit(3, 0, "unknown", "incomplete"),
    "empty": Audit(0, 0, "unknown", "incomplete"),
    "partial-leak": Audit(2, 1, "violation", "value"),
    "both": Audit(3, 2, "violation", "value"),
    "mixed": Audit(3, 3, "violation", "schema"),
}
CONTROL_SUMMARY = Summary(14, 37, 12, 9, 3, "violation")


@dataclass(frozen=True)
class Batch:
    model: Model
    traces: tuple[Trace, ...]
    assessment: Assessment
    forbidden_write: Check


@dataclass(frozen=True)
class Replay:
    batches: tuple[Batch, Batch]
    controls: tuple[Trace, ...]
    recovery: recovery_gate_report.Report
    ledger: write_audit_report.Report


def _controls(traces: tuple[Trace, ...]) -> tuple[Trace, ...]:
    """Inject faults into local observation copies only. Do not submit them to the queue."""

    def change(frame, name, value):
        return replace(
            frame, fields=tuple((k, value if k == name else v) for k, v in frame.fields)
        )

    def extra(frame, trace):
        return replace(frame, fields=frame.fields + (("order", trace.event.intent.binding),))

    def variant(name, trace):
        first, retry, stored = trace.frames
        key = trace.event.intent.key
        match name:
            case "clean":
                return trace.frames
            case "reordered":
                return stored, replace(first, fields=first.fields[::-1]), retry
            case "extra-first":
                return extra(first, trace), retry, stored
            case "key-retry":
                return first, change(retry, "evidence", key), stored
            case "cross-stored":
                return first, retry, traces[0].frames[2]
            case "duplicate-retry":
                return first, replace(retry, fields=retry.fields + (retry.fields[0],)), stored
            case "bool-first":
                return change(first, "retries", bool(trace.event.retries)), retry, stored
            case "extra-stored":
                return first, retry, extra(stored, trace)
            case "missing-retry":
                return first, stored
            case "missing-field":
                return first, retry, replace(stored, fields=stored.fields[:-1])
            case "empty":
                return ()
            case "partial-leak":
                return change(first, "incident", key), stored
            case "both":
                return change(first, "incident", key), change(retry, "evidence", key), stored
            case "mixed":
                return (
                    change(first, "incident", key),
                    extra(change(retry, "evidence", key), trace),
                    extra(stored, trace),
                )
            case _:
                raise ValueError("등록되지 않은 대조 조건입니다.")

    return tuple(
        replace(t, frames=variant(name, t)) for name, t in zip(CONTROLS, traces, strict=True)
    )


def replay(pg: Postgres | None = None) -> Replay:
    captured = {}

    def record(event: Event, sent: tuple[Ticket, ...], stored: Ticket):
        if len(sent) != 2 or event.incident in captured:
            raise ValueError("기본 이관표의 전달 횟수 또는 사건 수가 달라졌습니다.")
        captured[event.incident] = Trace(
            event,
            (snapshot("first", sent[0]), snapshot("retry", sent[1]), snapshot("stored", stored)),
        )

    source = write_audit_trial.replay(pg, handoff=record)
    ledger = write_audit_report.project(source)
    batches = []
    for batch, run, previous in zip(source.batches, ledger.runs, source.source.runs, strict=True):
        observations = []
        for sample in batch.samples:
            if recovery_gate_trial.GOALS[sample.name] != "handoff":
                continue
            item = sample.trail.intent
            incident = digest(["incident-68", batch.model, item.binding, sample.name])
            trace = captured.pop(incident, None)
            if trace is None or trace.event.intent != item:
                raise ValueError("기본 이관 사건과 주문의 연결이 다릅니다.")
            observations.append(trace)
        if len(observations) != previous.base.tickets:
            raise ValueError("기본 이관 사건 수가 다릅니다.")
        batches.append(
            Batch(
                batch.model,
                tuple(observations),
                previous.base.assessment,
                run.base.summary.forbidden_write,
            )
        )
    if captured:
        raise ValueError("대상 외 이관 사건이 있습니다.")
    small, large = batches
    controls = _controls(large.traces[: len(CONTROLS)])
    for trace in (*small.traces, *large.traces, *controls):
        validate_trace(trace)
    return Replay((small, large), controls, source.source, ledger)
