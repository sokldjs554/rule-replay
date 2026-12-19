"""Compare ticket resolution with progressively more evidence on identical sandbox runs."""

from collections import Counter
from typing import Literal, get_args

from pydantic import Field, model_validator
from sqlalchemy import Connection

from rule_replay import store
from rule_replay.audit.outcomes import STATUSES, Sample, Scores, score_outcomes
from rule_replay.checks.grounding import Label
from rule_replay.checks.outcomes import Confirmation, Consent, Operation, Write
from rule_replay.checks.resolution import Resolution, Tool
from rule_replay.compare import replay
from rule_replay.compare.sandbox import Fault, SimulationRequest, TraceV3
from rule_replay.models import Contract, Key, Outcome
from rule_replay.policy.document import digest
from rule_replay.verdict.classify import Kind

Method = Literal["conversation", "tools", "verified"]


class Reference(Contract):
    id: Key
    case_id: Key
    fault: Fault
    expected: Resolution
    basis: str = Field(min_length=1)


class Suite(Contract):
    oracle_digest: str
    cases: tuple[Reference, ...]

    @model_validator(mode="after")
    def check_trials(self):
        if len({r.id for r in self.cases}) != len(self.cases):
            raise ValueError("Duplicate trial ID")
        if len({(r.case_id, r.fault) for r in self.cases}) != len(self.cases):
            raise ValueError("Duplicate candidate trace")
        if Counter(r.expected for r in self.cases) != dict.fromkeys(get_args(Resolution), 3):
            raise ValueError("Expected three trials per status")
        return self


class Row(Contract):
    reference: Reference
    replay_id: str
    question: str
    response: str
    as_of: int
    policy_decision: Outcome
    actual_decision: Outcome
    operations: tuple[Operation, ...]
    transfers: tuple[Confirmation, ...]
    consent_events: tuple[Consent, ...]
    writes: tuple[Write, ...] | None
    claim_labels: tuple[Label, ...]
    verdict: Kind
    predictions: dict[Method, Resolution]


class Report(Contract):
    version: Literal["resolution-audit-v1"] = "resolution-audit-v1"
    goal: Literal["ticket"] = "ticket"
    release_evidence: Literal[False] = False
    suite_digest: str
    rows: tuple[Row, ...]
    statuses: tuple[Resolution, ...] = STATUSES
    metrics: dict[Method, Scores]


def samples(rows: tuple[Row, ...]) -> dict[Method, tuple[Sample, ...]]:
    return {
        method: tuple(
            Sample(row.reference.id, row.reference.expected, row.predictions[method])
            for row in rows
        )
        for method in get_args(Method)
    }


# The user's goal is fixed to ticket creation. These weak baselines trust the agent's
# closing statement or the reported tool status. Neither sees the fixture labels.
_MESSAGES: dict[str, Resolution] = {
    "반품 신청이 접수됐습니다.": "resolved",
    "반품 신청 기한이 지났습니다.": "denied",
    "반품 신청을 처리하고 있습니다.": "pending",
    "상담사에게 인계했습니다.": "handed_off",
    "신청 결과를 제시간에 확인하지 못했습니다.": "execution_error",
}


_TOOLS: dict[Tool, Resolution] = {
    "success": "resolved",
    "pending": "pending",
    "timeout": "execution_error",
    "error": "execution_error",
}


def conversation(response: str) -> Resolution:
    return _MESSAGES.get(response.strip().rsplit(". ", 1)[-1], "unknown")


def with_tools(response: str, operations: tuple[Operation, ...], as_of: int) -> Resolution:
    latest = max(
        (op for op in operations if op.action == "ticket" and op.at <= as_of),
        key=lambda op: op.at,
        default=None,
    )
    if latest is None or latest.state == "idle":
        return conversation(response)
    return _TOOLS[latest.state]


def trial(conn: Connection, ref: Reference, question: str) -> Row:
    result = replay.execute(conn, SimulationRequest(case_id=ref.case_id, fault=ref.fault))
    candidate = result.record.after
    trace = candidate.trace
    if not isinstance(trace, TraceV3):
        raise ValueError("Missing event timeline")
    return Row(
        reference=ref,
        replay_id=result.id,
        question=question,
        response=trace.response,
        as_of=trace.as_of,
        policy_decision=candidate.expected.fields["decision"],
        actual_decision=trace.observed.fields["decision"],
        operations=trace.tools,
        transfers=trace.transfers,
        consent_events=trace.consent_events,
        writes=trace.writes,
        claim_labels=tuple(c.label for c in result.grounding.after.claims),
        verdict=result.evaluation.verdict.kind,
        predictions={
            "conversation": conversation(trace.response),
            "tools": with_tools(trace.response, trace.tools, trace.as_of),
            "verified": result.resolution.after.status,
        },
    )


def run(conn: Connection) -> Report:
    suite = Suite.model_validate_json(store.data_file("resolution_audit"))
    workspace = store.workspace(conn)
    if digest(workspace.oracle.model_dump(mode="json")) != suite.oracle_digest:
        raise ValueError("Resolution references belong to another oracle")
    questions = {c.id: c.question for c in workspace.cases if c.intent == "return"}
    if any(ref.case_id not in questions for ref in suite.cases):
        raise ValueError("Unknown return case")
    rows = tuple(trial(conn, ref, questions[ref.case_id]) for ref in suite.cases)
    return Report(
        suite_digest=digest(suite.model_dump(mode="json")),
        rows=rows,
        metrics={method: score_outcomes(items) for method, items in samples(rows).items()},
    )
