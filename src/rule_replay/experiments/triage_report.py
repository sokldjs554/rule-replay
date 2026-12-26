"""Publish only verified, anonymized paths. Controls never contribute to base totals."""

from typing import Literal

from rule_replay.experiments import deferred_report
from rule_replay.experiments import triage_trial as trial
from rule_replay.experiments.deferred_trial import Ledger
from rule_replay.experiments.preflight_inputs import Model
from rule_replay.experiments.reconcile_trial import CASES, Script
from rule_replay.experiments.triage import recover_once
from rule_replay.experiments.triage_inputs import Outcome
from rule_replay.models import Contract
from rule_replay.policy.document import digest

FINGERPRINT = "9aeda1fc56f3314d1efe65650d6569eec17227b971950c319e114a2de6001be5"


class Trace(Contract):
    name: str
    prior_reason: str
    retries: int
    calls: tuple[Literal["claim", "read"], ...]
    reply: bool | Literal["locked", "timeout"] | None
    writes: int
    saved: bool
    result: Outcome


class Group(Contract):
    cases: int
    claims: int
    reads: int
    writes: int
    confirmations: int
    handoffs: int
    saved_in_handoff: int
    false_confirmations: int
    traces: tuple[Trace, ...]


class Run(Contract):
    model: Model
    orders: int
    attempts: int
    before: int
    confirmed: int
    base: Group
    controls: Group


class Report(Contract):
    dataset: Literal["return-triage-67"] = "return-triage-67"
    runs: tuple[Run, Run]
    release_evidence: Literal[False] = False


def _group(rows: list[Trace], orders: int) -> Group:
    paths = {}
    for row in rows:
        if paths.setdefault(row.name, row) != row:
            raise ValueError("주문별 이관 경로가 다릅니다.")
    if len(rows) != orders * len(paths):
        raise ValueError("이관 사례 수가 다릅니다.")
    return Group(
        cases=len(rows),
        claims=sum("claim" in r.calls for r in rows),
        reads=sum("read" in r.calls for r in rows),
        writes=sum(r.writes for r in rows),
        confirmations=sum(r.result.action == "confirm" for r in rows),
        handoffs=sum(r.result.action == "handoff" for r in rows),
        saved_in_handoff=sum(r.saved and r.result.action == "handoff" for r in rows),
        false_confirmations=sum(not r.saved and r.result.action == "confirm" for r in rows),
        traces=tuple(paths.values()),
    )


def measure(source: deferred_report.Run, db: Ledger) -> Run:
    batch = trial.source_requests(source)
    rows = trial.run(batch, db, recover_once)
    expected = (
        (case, schedule)
        for _ in batch
        for case in CASES
        if case.name in trial.BASE
        for schedule in (
            (trial.LOCK, *trial.CONTROLS) if case.name == "in-flight" else (trial.BASE[case.name],)
        )
    )
    base, controls = [], []
    for row, (case, schedule) in zip(rows, expected, strict=True):
        if (
            row.errors
            or row.scenario != case.name
            or row.condition != schedule.name
            or row.prior_reason != case.expected.reason
            or row.retries != case.calls.count("retry")
            or row.calls != schedule.calls
            or row.writes != schedule.writes
            or row.saved is not (schedule.final == "commit")
            or row.result != schedule.expected
        ):
            raise ValueError("이관 기록이 사전 정의한 조건과 다릅니다.")
        is_base = row.condition == "base"
        group = base if is_base else controls
        group.append(
            Trace(
                name=row.scenario if is_base else row.condition,
                prior_reason=row.prior_reason,
                retries=row.retries,
                calls=row.calls,
                reply=row.reply,
                writes=row.writes,
                saved=row.saved,
                result=row.result,
            )
        )
    primary = _group(base, source.orders)
    alternate = _group(controls, source.orders)
    if primary.cases != source.review or source.confirmed + primary.cases != source.attempts:
        raise ValueError("실습 66의 잔여 검토 수와 다릅니다.")
    return Run(
        model=source.model,
        orders=source.orders,
        attempts=source.attempts,
        before=source.confirmed,
        confirmed=source.confirmed + primary.confirmations,
        base=primary,
        controls=alternate,
    )


def replay(db: Ledger) -> Report:
    small, large = deferred_report.report().runs
    return Report(runs=(measure(small, db), measure(large, db)))


def report() -> Report:
    result = replay(Script())
    if digest(result.model_dump(mode="json")) != FINGERPRINT:
        raise ValueError("접수 이관 기록이 고정 결과와 다릅니다.")
    return result


if __name__ == "__main__":
    print(report().model_dump_json(indent=2))
