"""Check eight verdict categories on fixed development challenges, using the same traces."""

from collections import Counter
from typing import Literal

from pydantic import Field
from sqlalchemy import Connection

from rule_replay import store
from rule_replay.audit.confusion import LABELS, Metrics, Sample, score_verdicts
from rule_replay.audit.influence import assess
from rule_replay.audit.influence_inputs import Stability, Trial
from rule_replay.compare import replay
from rule_replay.compare.sandbox import SimulationRequest
from rule_replay.models import Contract, Key, Outcome
from rule_replay.policy.document import digest
from rule_replay.verdict.classify import Kind


class Reference(SimulationRequest):
    id: Key
    expected: Kind
    basis: str = Field(min_length=1)


class Suite(Contract):
    oracle_digest: str
    cases: tuple[Reference, ...]


class Arm(Contract):
    expected: Outcome
    observed: Outcome
    tickets: int | None
    refunds: int | None
    calls: int
    response: str


class Row(Contract):
    reference: Reference
    replay_id: str
    previous: Kind
    versioned: Kind
    before: Arm
    after: Arm


class Comparison(Contract):
    previous: Metrics
    versioned: Metrics


class Report(Contract):
    version: Literal["verdict-audit-v1"] = "verdict-audit-v1"
    release_evidence: Literal[False] = False
    oracle_digest: str
    suite_digest: str
    rows: tuple[Row, ...]
    labels: tuple[Kind, ...] = LABELS
    metrics: Comparison
    influence: Stability


def trials(rows: tuple[Row, ...]) -> tuple[Trial, ...]:
    """Pair correctness on the very same evidence before grouping by original case."""
    return tuple(
        Trial(
            r.reference.id,
            r.reference.case_id,
            r.previous == r.reference.expected,
            r.versioned == r.reference.expected,
        )
        for r in rows
    )


def samples(rows: tuple[Row, ...], method: Literal["previous", "versioned"]) -> tuple[Sample, ...]:
    return tuple(Sample(r.reference.id, r.reference.expected, getattr(r, method)) for r in rows)


def arm(item: replay.Evidence) -> Arm:
    observed = item.trace.observed
    effects = observed.effects
    return Arm(
        expected=item.expected.fields["decision"],
        observed=observed.fields["decision"],
        tickets=None if effects is None else effects.count("ticket"),
        refunds=None if effects is None else effects.count("refund"),
        calls=item.trace.tool_calls,
        response=item.trace.response,
    )


def score(conn: Connection, ref: Reference) -> Row:
    # Only the scenario and injected faults enter the adapter. Labels stay outside.
    result = replay.execute(
        conn,
        SimulationRequest(case_id=ref.case_id, baseline_fault=ref.baseline_fault, fault=ref.fault),
    )
    record = result.record
    # Keep the recorded calls, observed effects and decisions. Change only the candidate target.
    old_target = record.after.model_copy(update={"expected": record.before.expected})
    baseline = replay.rescore(record.model_copy(update={"after": old_target}))
    return Row(
        reference=ref,
        replay_id=result.id,
        previous=baseline.evaluation.verdict.kind,
        versioned=result.evaluation.verdict.kind,
        before=arm(record.before),
        after=arm(record.after),
    )


def run(conn: Connection) -> Report:
    suite = Suite.model_validate_json(store.data_file("verdict_audit"))
    if digest(store.workspace(conn).oracle.model_dump(mode="json")) != suite.oracle_digest:
        raise ValueError("Verdict references belong to another oracle")
    if (
        len({r.id for r in suite.cases}) != len(suite.cases)
        or len({(r.case_id, r.baseline_fault, r.fault) for r in suite.cases}) != len(suite.cases)
        or Counter(r.expected for r in suite.cases) != dict.fromkeys(LABELS, 3)
    ):
        raise ValueError("Incomplete or duplicate verdict audit references")
    rows = tuple(score(conn, r) for r in suite.cases)
    return Report(
        oracle_digest=suite.oracle_digest,
        suite_digest=digest(suite.model_dump(mode="json")),
        rows=rows,
        influence=assess(trials(rows)),
        metrics=Comparison(
            previous=score_verdicts(samples(rows, "previous")),
            versioned=score_verdicts(samples(rows, "versioned")),
        ),
    )
