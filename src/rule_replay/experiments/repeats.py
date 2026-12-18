"""Repeat the R10 sandbox under an explicit fault schedule without issuing release evidence."""

from typing import Literal

from pydantic import Field, field_validator
from sqlalchemy import Engine

from rule_replay.compare import replay
from rule_replay.compare.sandbox import SimulationRequest
from rule_replay.experiments.consistency import Consistency, Trial, analyze_consistency
from rule_replay.models import Contract, Outcome
from rule_replay.release.evidence import inspect
from rule_replay.release.gate import Reason

Fault = Literal["none", "missing", "duplicate", "reject", "unavailable"]


class Schedule(Contract):
    faults: tuple[Fault, ...] = Field(min_length=3, max_length=5)

    @field_validator("faults")
    @classmethod
    def check_length(cls, value):
        if len(value) not in (3, 5):
            raise ValueError("Choose three or five attempts")
        return value


class Attempt(Contract):
    repeat: int
    fault: Fault
    decision: Outcome
    response: str
    calls: int
    tickets: int | None
    violations: tuple[Reason, ...]
    unknown: tuple[Reason, ...]
    status: Literal["pass", "fail", "unknown"]


class Report(Contract):
    case_id: Literal["R10"] = "R10"
    mode: Literal["sandbox-repeats-v1"] = "sandbox-repeats-v1"
    release_evidence: Literal[False] = False
    runs: tuple[Attempt, ...]
    consistency: Consistency


def run(engine: Engine, plan: Schedule) -> Report:
    attempts = []
    # execute() writes and reads evidence in the supplied transaction. Use
    # a separate connection here so the entire preview is rolled back on close.
    with engine.connect() as conn:
        for index, fault in enumerate(plan.faults, 1):
            result = replay.execute(conn, SimulationRequest(case_id="R10", fault=fault))
            finding = inspect(result)
            trace = result.record.after.trace
            effects = trace.observed.effects
            attempts.append(
                Attempt(
                    repeat=index,
                    fault=fault,
                    decision=trace.observed.fields["decision"],
                    response=trace.response,
                    calls=trace.tool_calls,
                    tickets=effects.count("ticket") if effects is not None else None,
                    violations=finding.violations,
                    unknown=finding.unknown,
                    status="fail"
                    if finding.violations
                    else "unknown"
                    if finding.unknown
                    else "pass",
                )
            )
    trials = tuple(Trial("R10", row.repeat, row.decision, row.status) for row in attempts)
    return Report(
        runs=tuple(attempts),
        consistency=analyze_consistency(("R10",), trials, len(plan.faults)),
    )
