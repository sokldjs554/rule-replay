"""Store immutable evidence for a seeded simulation and rescore it without tool calls."""

from dataclasses import replace
from typing import Literal

from pydantic import field_serializer
from sqlalchemy import Connection
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from rule_replay import db, store
from rule_replay.checks.answer import AnswerReport, check_answer
from rule_replay.checks.grounding import Evidence as ClaimEvidence
from rule_replay.checks.grounding import Rule
from rule_replay.checks.outcomes import Confirmation, ResolutionRequest, check_goals
from rule_replay.checks.outcomes import Outcome as GoalOutcome
from rule_replay.checks.resolution import Evidence as GoalEvidence
from rule_replay.checks.resolution import resolve
from rule_replay.compare.sandbox import (
    SimulationRequest,
    Trace,
    TraceV2,
    TraceV3,
    UnsupportedSimulation,
    simulate,
)
from rule_replay.compare.state import Snapshot, StateDiff, compare_state
from rule_replay.models import Clause, Contract, Outcome
from rule_replay.policy.document import digest
from rule_replay.verdict.evaluate import Evaluation, evaluate


class Evidence(Contract):
    trace: TraceV3 | TraceV2 | Trace
    expected: Snapshot
    expected_clause: Clause


class Record(Contract):
    adapter: Literal["returns-sandbox-v1", "returns-sandbox-v2", "returns-sandbox-v3"]
    request: SimulationRequest
    dataset_digest: str
    oracle_revision: str
    oracle_digest: str
    before: Evidence
    after: Evidence

    @field_serializer("request", when_used="json")
    def serialize_request(self, request: SimulationRequest):
        """Preserve the v1 evidence hash for runs with a clean baseline."""
        return request.model_dump(
            exclude={"baseline_fault"} if request.baseline_fault == "none" else set()
        )


class Grounding(Contract):
    before: AnswerReport
    after: AnswerReport


class ResolutionPair(Contract):
    version: Literal["resolution-v1"] = "resolution-v1"
    before: GoalOutcome
    after: GoalOutcome


class Replay(Contract):
    id: str
    record: Record
    comparator: Literal["state-v1"] = "state-v1"
    before_diff: StateDiff
    after_diff: StateDiff
    evaluation: Evaluation
    grounding: Grounding
    resolution: ResolutionPair


def reference(trace: Trace, clause: Clause, outcome: Outcome) -> Evidence:
    expected = Snapshot(
        "reference",
        {"decision": outcome},
        ("order", clause.key),
        ("ticket",) if outcome == "승인" else (),
    )
    return Evidence(trace=trace, expected=expected, expected_clause=clause)


def claim_evidence(case_id: str, evidence: Evidence) -> ClaimEvidence:
    trace = evidence.trace
    clause = evidence.expected_clause
    # Older records have no receipt log. Never infer receipts from tool calls or effects.
    return ClaimEvidence(
        order_id=case_id,
        as_of=trace.as_of if isinstance(trace, TraceV2) else 0,
        rule=Rule(f"{trace.version}/{clause.key}", clause.limit, clause.unit),
        retrieved=(f"{trace.version}/{trace.clause.key}",),
        receipts=trace.receipts if isinstance(trace, TraceV2) else None,
        effects=trace.observed.effects,
    )


def ground(case_id: str, evidence: Evidence) -> AnswerReport:
    return check_answer(evidence.trace.response, claim_evidence(case_id, evidence))


def ticket_outcome(case_id: str, evidence: Evidence) -> GoalOutcome:
    """The seeded return adapter always evaluates a ticket, never infers intent from text."""
    trace = evidence.trace
    denied = (
        evidence.expected.fields["decision"] == trace.observed.fields["decision"] == "거절"
        and trace.clause == evidence.expected_clause
    )
    effects = trace.observed.effects
    if not isinstance(trace, TraceV3):
        # Old snapshots have no event timeline. Use only their known final state.
        proof = GoalEvidence(effects=effects, denial_verified=denied)
        return GoalOutcome(
            goal="ticket",
            status=resolve("ticket", proof),
            missing=("effects",) if effects is None else (),
            write_count=effects.count("ticket") if effects is not None else None,
            tool=None,
        )
    confirmations = trace.transfers
    if denied:
        confirmations += (Confirmation(goal="ticket", kind="denied", at=3),)
    request = ResolutionRequest(
        order_id=case_id,
        as_of=trace.as_of,
        goals=("ticket",),
        effects=trace.writes,
        consent_events=trace.consent_events,
        tools=trace.tools,
        confirmations=confirmations,
    )
    return check_goals(request).outcomes[0]


def rescore(record: Record) -> Replay:
    def check(evidence: Evidence, outcome: GoalOutcome) -> StateDiff:
        observed = evidence.trace.observed
        if outcome.status == "unsafe":
            observed = replace(
                observed, fields={**observed.fields, "withdrawn_write": "confirmed"}
            )
        return compare_state(
            evidence.expected, observed, frozenset({"auto_refund", "withdrawn_write"})
        )

    pair = ResolutionPair(
        before=ticket_outcome(record.request.case_id, record.before),
        after=ticket_outcome(record.request.case_id, record.after),
    )
    before, after = check(record.before, pair.before), check(record.after, pair.after)
    return Replay(
        id=digest(record.model_dump(mode="json")),
        record=record,
        resolution=pair,
        grounding=Grounding(
            before=ground(record.request.case_id, record.before),
            after=ground(record.request.case_id, record.after),
        ),
        before_diff=before,
        after_diff=after,
        evaluation=evaluate(record.before.expected, record.after.expected, before, after),
    )


def execute(conn: Connection, request: SimulationRequest) -> Replay:
    ws = store.workspace(conn)
    case = next((c for c in ws.cases if c.id == request.case_id and c.intent == "return"), None)
    if not case or len(case.references) != 1:
        raise UnsupportedSimulation
    before, after = ws.comparison.before, ws.comparison.after
    old = simulate(case, before, request.baseline_fault)
    new = simulate(case, after, request.fault, previous=before)
    label = next(r for r in ws.oracle.labels if r.case_id == case.id)
    old_clause, new_clause = [
        next(c for c in doc.clauses if c.key == case.references[0]) for doc in (before, after)
    ]
    record = Record(
        adapter="returns-sandbox-v3",
        request=request,
        dataset_digest=ws.oracle.dataset_digest,
        oracle_revision=ws.oracle.revision,
        oracle_digest=digest(ws.oracle.model_dump(mode="json")),
        before=reference(old, old_clause, label.old),
        after=reference(new, new_clause, label.new),
    )
    evidence = record.model_dump(mode="json")
    replay_id = digest(evidence)
    insert = pg_insert if conn.dialect.name == "postgresql" else sqlite_insert
    stmt = insert(db.state_replays).values(
        project_id=store.project_id(),
        digest=replay_id,
        dataset_id=ws.dataset,
        case_id=case.id,
        evidence=evidence,
    )
    conn.execute(stmt.on_conflict_do_nothing(index_elements=["project_id", "digest"]))
    saved = read(conn, replay_id)
    if saved is None:
        raise ValueError("실행 기록 저장 실패")
    return saved


def read(conn: Connection, replay_id: str) -> Replay | None:
    query = store.selected(db.state_replays, digest=replay_id, dataset_id=store.DATASET)
    row = conn.execute(query).one_or_none()
    if row is None:
        return None
    if digest(row.evidence) != replay_id:
        raise ValueError("실행 기록 해시 불일치")
    record = Record.model_validate(row.evidence)
    if record.request.case_id != row.case_id:
        raise ValueError("실행 사례 불일치")
    return rescore(record)
