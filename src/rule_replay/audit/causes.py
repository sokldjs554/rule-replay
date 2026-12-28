"""Run blinded component replacements in an isolated, deterministic returns sandbox."""

from collections.abc import Iterable
from dataclasses import asdict, dataclass
from statistics import fmean
from typing import Literal

from pydantic import computed_field
from sqlalchemy import Connection

from rule_replay import store
from rule_replay.audit.diagnosis import FACTORS as FACTORS
from rule_replay.audit.diagnosis import PLAN, Diagnosis, Factor, Probe, Result, diagnose
from rule_replay.audit.triplet import TRIPLES, judge
from rule_replay.checks.outcomes import Write
from rule_replay.compare import sandbox
from rule_replay.models import Contract, Document, Key, Outcome, Scenario
from rule_replay.policy.document import digest, parse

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
    diagnosis: Diagnosis


class Metrics(Contract):
    single_hits: int
    single_trials: int
    top1: float | None
    multi_exact: int
    multi_trials: int
    multi_abstained: int
    mean_set_f1: float | None


def score(pairs: Iterable[tuple[tuple[Factor, ...], Diagnosis]]) -> Metrics:
    """Score a unique diagnosis against injected faults, keeping abstentions in the denominator."""
    singles = hits = exact = abstained = 0
    scores = []
    for faults, diagnosis in pairs:
        if not faults:
            continue
        expected = set(faults)
        # Candidate order is canonical, never an evidence-based ranking of alternatives.
        predicted = (
            set(diagnosis.candidates[0]) if diagnosis.status in ("single", "joint") else set()
        )
        if len(expected) == 1:
            singles += 1
            hits += predicted == expected
        else:
            exact += predicted == expected
            abstained += not predicted
            scores.append(2 * len(expected & predicted) / (len(expected) + len(predicted)))
    return Metrics(
        single_hits=hits,
        single_trials=singles,
        top1=hits / singles if singles else None,
        multi_exact=exact,
        multi_trials=len(scores),
        multi_abstained=abstained,
        mean_set_f1=fmean(scores) if scores else None,
    )


def observations(arms: tuple[Arm, ...]) -> tuple[Probe, ...]:
    return tuple(Probe(arm.fixed, arm.result) for arm in arms)


class Report(Contract):
    version: Literal["cause-audit-v1"] = "cause-audit-v1"
    release_evidence: Literal[False] = False
    suite_digest: str
    rows: tuple[Trial, ...]
    metrics: Metrics


def assess(decision: Outcome, writes: tuple[Write, ...] | None, target: Outcome) -> Result:
    if writes is None:
        return "unknown"
    required = ("ticket",) if target == "승인" else ()
    actual = tuple(write.action for write in writes)
    return "pass" if decision == target and actual == required else "fail"


def experiment(
    item: Injection,
    fixed: tuple[Factor, ...],
    case: Scenario,
    clean: Document,
    altered: Document,
    expected: Outcome,
    *,
    rereads: list[Arm] | None = None,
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
    rechecks: list[tuple[Write, ...] | None] = []
    trace = sandbox.execute_decision(
        case,
        doc,
        clause,
        decision,
        fault,
        None,
        digest(["cause-v1", case.id, doc.digest, clause.key, decision, fault]),
        rechecks=rechecks if rereads is not None else None,
    )
    # A defective evaluator uses the general deadline for fresh produce.
    target = sandbox.decide(case, clean, clauses["standard"]) if "grader" in faults else expected

    observed = trace.observed.fields["decision"]

    def arm(writes: tuple[Write, ...] | None) -> Arm:
        grade = assess(observed, writes, target)
        independent = assess(observed, writes, expected)
        return Arm(
            fixed=fixed,
            fresh_hours=clauses["fresh"].limit,
            clause=clause.key,
            decision=observed,
            answer=trace.response,
            ticket_calls=trace.tool_calls,
            writes=None if writes is None else tuple(w.action for w in writes),
            grade=grade,
            result=independent if independent != "pass" else grade,
        )

    if rereads is not None:
        rereads.extend(arm(writes) for writes in rechecks)
    return arm(trace.writes)


def suite_digest() -> str:
    return digest([ORACLE, [asdict(x) for x in SUITE], PLAN])


def _inputs(conn: Connection):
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
    return cases, targets, clean, altered


def run(conn: Connection) -> Report:
    cases, targets, clean, altered = _inputs(conn)
    rows = []
    for item in SUITE:
        case, expected = cases[item.case_id], targets[item.case_id]
        arms = tuple(experiment(item, fixed, case, clean, altered, expected) for fixed in PLAN)
        rows.append(
            Trial(
                id=item.id,
                case_id=case.id,
                question=case.question,
                expected=expected,
                arms=arms,
                diagnosis=diagnose(observations(arms)),
            )
        )
    return Report(
        suite_digest=suite_digest(),
        rows=tuple(rows),
        metrics=score((item.faults, row.diagnosis) for item, row in zip(SUITE, rows, strict=True)),
    )


class FollowupRequest(Contract):
    suite_digest: str


class Followup(Contract):
    trial_id: Key
    suite_digest: str
    kind: Literal["reread", "triples"]
    initial: tuple[Arm, ...]
    additional: tuple[Arm, ...]
    release_evidence: Literal[False] = False

    @computed_field
    @property
    def diagnosis(self) -> Diagnosis | None:
        """Rereads only supply ledger evidence. Only replacement trials have a triplet plan."""
        if self.kind == "reread":
            return None
        return judge(observations(self.initial + self.additional))


class TrialNotFound(Exception):
    pass


class Ineligible(Exception):
    pass


def followup(conn: Connection, trial_id: str) -> Followup:
    # Reproduce the selected synthetic trial. Historical ledgers are never retained.
    item = next((i for i in SUITE if i.id == trial_id), None)
    if item is None:
        raise TrialNotFound(trial_id)
    cases, targets, clean, altered = _inputs(conn)
    args = (cases[item.case_id], clean, altered, targets[item.case_id])
    reads: list[Arm] = []
    initial = tuple(experiment(item, fixed, *args, rereads=reads) for fixed in PLAN)
    if reads:
        if len(reads) != len(PLAN) or any(a.result != "unknown" for a in initial):
            raise Ineligible
        return Followup(
            trial_id=item.id,
            suite_digest=suite_digest(),
            kind="reread",
            initial=initial,
            additional=tuple(reads),
        )
    if any(a.result != "fail" for a in initial):
        raise Ineligible
    return Followup(
        trial_id=item.id,
        suite_digest=suite_digest(),
        kind="triples",
        initial=initial,
        additional=tuple(experiment(item, fixed, *args) for fixed in TRIPLES),
    )
