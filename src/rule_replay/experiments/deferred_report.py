"""Compare the submitted follow-up to the frozen recovery baseline without exposing keys."""

from typing import Literal

from rule_replay.experiments import deferred_trial as trial
from rule_replay.experiments import reconcile_report
from rule_replay.experiments.deferred import verify_later
from rule_replay.experiments.deferred_inputs import Result
from rule_replay.experiments.preflight_inputs import Model
from rule_replay.experiments.reconcile_trial import Script
from rule_replay.models import Contract
from rule_replay.policy.document import digest

FINGERPRINT = "574b54ef01ce6d76682195c97cffd07bb3ef9cd8b649c1272ccfedbc960ffaf3"


class Check(Contract):
    condition: str
    elapsed_ms: int
    observed_ms: int | None
    reads: int
    result: Result


class Run(Contract):
    model: Model
    orders: int
    attempts: int
    before: int
    recovered: int
    confirmed: int
    review: int
    reads: int
    controls: int
    control_reads: int
    control_confirms: int
    checks: tuple[Check, ...]


class Report(Contract):
    dataset: Literal["return-deferred-66"] = "return-deferred-66"
    runs: tuple[Run, Run]
    release_evidence: Literal[False] = False


def measure(source: reconcile_report.Result, db: trial.Ledger) -> Run:
    batch = trial.source_requests(source)
    rows = trial.run(batch, db, verify_later)
    expected = [
        (trace, condition)
        for _ in batch
        for trace in source.traces
        for condition in (
            (trial.BASE, *trial.CONTROLS) if trace.scenario in trial.TARGETS else (trial.KEEP,)
        )
    ]
    checks = {}
    base = []
    controls = []
    for row, (trace, condition) in zip(rows, expected, strict=True):
        if (
            row.errors
            or row.scenario != trace.scenario
            or row.previous != trace.decision
            or row.condition != condition.name
            or row.reads != condition.reads
            or row.result != condition.expected
        ):
            raise ValueError("접수 재확인 기록이 예상 경로와 다릅니다.")
        (base if row.condition == "base" else controls).append(row)
        if condition is trial.KEEP:
            continue
        # Both timeout paths must agree across all orders before publishing one example.
        check = Check(
            condition=row.condition,
            elapsed_ms=condition.elapsed_ms,
            observed_ms=row.observed_ms,
            reads=row.reads,
            result=row.result,
        )
        if checks.setdefault(row.condition, check) != check:
            raise ValueError("주문별 재확인 경로가 다릅니다.")
    before = sum(row.previous.action == "confirm" for row in base)
    recovered = sum(row.result.action == "confirm" for row in base)
    if (
        len(base) != source.attempts
        or before != source.confirmed
        or recovered != source.saved_in_review
        or len(controls) != len(trial.CONTROLS) * recovered
    ):
        raise ValueError("기존 접수 복구 결과와 일치하지 않습니다.")
    return Run(
        model=source.model,
        orders=len(batch),
        attempts=len(base),
        before=before,
        recovered=recovered,
        confirmed=before + recovered,
        review=len(base) - before - recovered,
        reads=sum(row.reads for row in base),
        controls=len(controls),
        control_reads=sum(row.reads for row in controls),
        control_confirms=sum(row.result.action == "confirm" for row in controls),
        checks=tuple(checks.values()),
    )


def replay(db: trial.Ledger) -> Report:
    small, large = reconcile_report.report().runs
    return Report(runs=(measure(small, db), measure(large, db)))


def report() -> Report:
    result = replay(Script())
    if digest(result.model_dump(mode="json")) != FINGERPRINT:
        raise ValueError("접수 재확인 기록이 고정 결과와 다릅니다.")
    return result


if __name__ == "__main__":
    print(report().model_dump_json(indent=2))
