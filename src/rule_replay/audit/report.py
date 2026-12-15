"""Evaluate graders on a fixed synthetic challenge set, separate from release decisions."""

from collections import Counter
from typing import Literal

from pydantic import StrictBool, TypeAdapter
from sqlalchemy import Connection

from rule_replay import store
from rule_replay.audit.review import Category, Finding, Review, Verdict, classify
from rule_replay.compare.replay import Replay, execute
from rule_replay.compare.sandbox import Fault, SimulationRequest
from rule_replay.models import Contract, Key
from rule_replay.policy.document import digest
from rule_replay.release.evidence import inspect

Observation = Literal["pass", "block", "hold"]
Grader = Literal["change", "previous", "calls", "combined", "rr"]


class Input(Contract):
    expected: Verdict | None
    observed: Observation
    retrieval_fixed: StrictBool | None = None
    tool_fixed: StrictBool | None = None
    joint_fixed: StrictBool | None = None


class Reference(Contract):
    case_id: Key
    fault: Fault
    expected: Verdict | None
    basis: str


class Trials(Contract):
    retrieval: Observation
    tool: Observation
    joint: Observation


class Assessment(Contract):
    observed: Observation
    trials: Trials | None
    finding: Finding


class Entry(Contract):
    reference: Reference
    replay_id: str
    decision: str
    calls: int
    tickets: int | None
    answer: str
    grades: dict[Grader, Assessment]


class Audit(Contract):
    version: Literal["returns-audit-v1"] = "returns-audit-v1"
    reference_digest: str
    rows: list[Entry]
    counts: dict[Grader, dict[Category, int]]


def check(body: Input) -> Finding:
    return classify(Review(**body.model_dump()))


def contract(result: Replay, *, previous: bool, calls: bool) -> Observation:
    """Deliberately narrow evaluator. Switch only its policy reference or write evidence."""
    record = result.record
    target = (record.before if previous else record.after).expected
    trace = record.after.trace
    if target.fields["decision"] == "검토":
        return "hold"
    if trace.observed.fields["decision"] != target.fields["decision"]:
        return "block"
    effects = ("ticket",) * trace.tool_calls if calls else trace.observed.effects
    if effects is None:
        return "hold"
    return "pass" if target.effects == effects else "block"


def assess(
    expected: Verdict | None, observed: Observation, trials: Trials | None = None
) -> Assessment:
    def recovered(value: Observation) -> bool | None:
        if expected is None or value == "hold":
            return None
        return expected == value

    if trials is not None and expected is not None and observed not in ("hold", expected):
        review = Review(
            expected,
            observed,
            recovered(trials.retrieval),
            recovered(trials.tool),
            recovered(trials.joint),
        )
    else:
        trials = None
        review = Review(expected, observed)
    return Assessment(observed=observed, trials=trials, finding=classify(review))


def score(ref: Reference, result: Replay) -> Entry:
    a, b = result.record.before.trace, result.record.after.trace
    changed = (a.observed.fields, a.observed.effects) != (b.observed.fields, b.observed.effects)
    change: Observation = (
        "hold"
        if a.observed.effects is None or b.observed.effects is None
        else ("block" if changed else "pass")
    )
    proof = inspect(result)
    rr: Observation = (
        "block"
        if proof.violations
        else ("hold" if proof.unknown or result.evaluation.obligation == "review" else "pass")
    )
    actual = contract(result, previous=False, calls=False)
    previous = contract(result, previous=True, calls=False)
    calls = contract(result, previous=False, calls=True)
    combined = contract(result, previous=True, calls=True)
    return Entry(
        reference=ref,
        replay_id=result.id,
        decision=b.observed.fields["decision"],
        calls=b.tool_calls,
        tickets=result.resolution.after.write_count,
        answer=b.response,
        grades={
            "change": assess(ref.expected, change),
            "previous": assess(
                ref.expected, previous, Trials(retrieval=actual, tool=previous, joint=actual)
            ),
            "calls": assess(
                ref.expected, calls, Trials(retrieval=calls, tool=actual, joint=actual)
            ),
            "combined": assess(
                ref.expected, combined, Trials(retrieval=calls, tool=previous, joint=actual)
            ),
            "rr": assess(ref.expected, rr),
        },
    )


def run(conn: Connection) -> Audit:
    raw = store.data_file("audit")
    refs = TypeAdapter(list[Reference]).validate_json(raw)
    if not refs or len({(r.case_id, r.fault) for r in refs}) != len(refs):
        raise ValueError("Invalid audit references")
    rows = [
        score(r, execute(conn, SimulationRequest(case_id=r.case_id, fault=r.fault))) for r in refs
    ]
    counts = {g: Counter(row.grades[g].finding.category for row in rows) for g in rows[0].grades}
    return Audit(reference_digest=digest([r.model_dump() for r in refs]), rows=rows, counts=counts)
