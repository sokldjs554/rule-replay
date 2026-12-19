"""Run blinded component replacements in an isolated, deterministic returns sandbox."""

from dataclasses import asdict, dataclass
from itertools import combinations
from typing import Literal, get_args

from sqlalchemy import Connection

from rule_replay import store
from rule_replay.compare import sandbox
from rule_replay.models import Contract, Document, Key, Outcome, Scenario
from rule_replay.policy.document import digest, parse

Factor = Literal["retrieval", "model", "tool", "policy", "grader"]
Result = Literal["pass", "fail", "unknown"]
FACTORS: tuple[Factor, ...] = get_args(Factor)
PLAN = tuple(group for size in (0, 1, 2) for group in combinations(FACTORS, size))
ORACLE = "4b9f379a92d5cf4a601bf0beb6104c3dff546a62feb159faf738ebcc92e17aee"


@dataclass(frozen=True)
class Injection:
    id: str
    case_id: str
    faults: tuple[Factor, ...]
    unavailable: bool = False


# Used only to construct the simulator and evaluate it after diagnosis.
SUITE = (
    Injection("X01", "F72", ("retrieval",)),
    Injection("X02", "F72", ("retrieval", "tool")),
    Injection("X03", "F72", ("grader",)),
    Injection("X04", "F72", ("retrieval", "grader")),
    Injection("X05", "F72", ("policy",)),
    Injection("X06", "F72", ("model",)),
    Injection("X07", "F72", ("tool",)),
    Injection("X08", "F72", ("retrieval", "model")),
    Injection("X09", "F72", ("retrieval", "policy")),
    Injection("X10", "F72", ("model", "tool")),
    Injection("X11", "F72", ("model", "policy")),
    Injection("X12", "F72", ("model", "grader")),
    Injection("X13", "F72", ("tool", "policy")),
    Injection("X14", "F72", ("tool", "grader")),
    Injection("X15", "F72", ("policy", "grader")),
    Injection("X16", "F48", ("tool",)),
    Injection("X17", "F48", ("model", "tool")),
    Injection("X18", "F72", ()),
    Injection("X19", "F48", (), unavailable=True),
    Injection("X20", "F72", ("retrieval", "model", "tool")),
)


class Arm(Contract):
    fixed: tuple[Factor, ...]
    fresh_hours: int
    clause: Key
    decision: Outcome
    answer: str
    ticket_calls: int
    writes: tuple[Literal["ticket", "refund"], ...] | None
    grade: Result
    result: Result


class Trial(Contract):
    id: Key
    case_id: Key
    question: str
    expected: Outcome
    arms: tuple[Arm, ...]


class Report(Contract):
    version: Literal["cause-audit-v1"] = "cause-audit-v1"
    release_evidence: Literal[False] = False
    suite_digest: str
    rows: tuple[Trial, ...]


def assess(trace: sandbox.TraceV3, target: Outcome) -> Result:
    if trace.writes is None:
        return "unknown"
    required = ("ticket",) if target == "승인" else ()
    actual = tuple(write.action for write in trace.writes)
    return "pass" if trace.observed.fields["decision"] == target and actual == required else "fail"


def experiment(
    item: Injection,
    fixed: tuple[Factor, ...],
    case: Scenario,
    clean: Document,
    altered: Document,
    expected: Outcome,
) -> Arm:
    faults = set(item.faults).difference(fixed)
    doc = altered if "policy" in faults else clean
    clauses = {c.key: c for c in doc.clauses}
    clause = clauses["standard" if "retrieval" in faults else "fresh"]
    # A deterministic model double ignores the clause and uses the wrong default.
    decision = sandbox.decide(case, doc, clause)
    if "model" in faults:
        decision = "승인" if case.id == "F72" else "거절"
    fault: sandbox.Fault = "none"
    if item.unavailable:
        fault = "unavailable"
    elif "tool" in faults:
        if case.id == "F72":
            fault = "refund"
        elif decision == "승인":
            fault = "missing"
    # A fresh temporary ledger is committed and reopened read-only by the adapter.
    trace = sandbox.execute_decision(
        case,
        doc,
        clause,
        decision,
        fault,
        None,
        digest(["cause-v1", case.id, doc.digest, clause.key, decision, fault]),
    )
    # A defective evaluator uses the general deadline for fresh produce.
    target = sandbox.decide(case, clean, clauses["standard"]) if "grader" in faults else expected
    grade = assess(trace, target)
    independent = assess(trace, expected)
    return Arm(
        fixed=fixed,
        fresh_hours=clauses["fresh"].limit,
        clause=clause.key,
        decision=decision,
        answer=trace.response,
        ticket_calls=trace.tool_calls,
        writes=trace.observed.effects,
        grade=grade,
        result=independent if independent != "pass" else grade,
    )


def run(conn: Connection) -> Report:
    workspace = store.workspace(conn)
    if digest(workspace.oracle.model_dump(mode="json")) != ORACLE:
        raise ValueError("Unrecognized cause audit oracle")
    cases = {c.id: c for c in workspace.cases}
    targets = {label.case_id: label.new for label in workspace.oracle.labels}
    clean = workspace.comparison.after
    altered = parse(
        clean.policy.model_copy(
            update={"version": "v8-mutant", "text": clean.policy.text.replace("48시간", "96시간")}
        )
    )
    if altered.problems or not any(c.key == "fresh" and c.limit == 96 for c in altered.clauses):
        raise ValueError("Invalid policy mutation")
    rows = []
    for item in SUITE:
        case, expected = cases[item.case_id], targets[item.case_id]
        rows.append(
            Trial(
                id=item.id,
                case_id=case.id,
                question=case.question,
                expected=expected,
                arms=tuple(
                    experiment(item, fixed, case, clean, altered, expected) for fixed in PLAN
                ),
            )
        )
    return Report(
        suite_digest=digest([ORACLE, [asdict(x) for x in SUITE], PLAN]), rows=tuple(rows)
    )
