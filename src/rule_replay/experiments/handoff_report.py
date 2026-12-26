"""Verify every delivery and audit before projecting anonymous, per-condition traces."""

from typing import Literal

from rule_replay.experiments import handoff_trial as trial
from rule_replay.experiments import triage_report
from rule_replay.experiments.deferred_trial import Ledger
from rule_replay.experiments.handoff import audit_resolution, submit_handoff
from rule_replay.experiments.handoff_inputs import Resolution
from rule_replay.experiments.preflight_inputs import Model
from rule_replay.experiments.reconcile_trial import Script
from rule_replay.models import Contract
from rule_replay.policy.document import digest

FINGERPRINT = "895d4762e1c47499be8759110637ac144a6f6bba990f120ec7f6c2d642c163ff"


class Trace(Contract):
    scenario: str
    condition: str
    reads: int
    saved: bool
    result: Resolution


class Group(Contract):
    cases: int
    reads: int
    resolved: int
    pending: int
    disputed: int
    false_resolutions: int
    traces: tuple[Trace, ...]


class Run(Contract):
    model: Model
    orders: int
    puts: int
    tickets: int
    created: int
    duplicates: int
    conflicts: int
    base: Group
    controls: Group


class Report(Contract):
    dataset: Literal["return-handoff-68"] = "return-handoff-68"
    runs: tuple[Run, Run]
    release_evidence: Literal[False] = False


def _group(rows: list[Trace], orders: int) -> Group:
    paths = {}
    for row in rows:
        if paths.setdefault((row.scenario, row.condition), row) != row:
            raise ValueError("주문별 완료 검증 경로가 다릅니다.")
    if len(rows) != orders * len(paths):
        raise ValueError("완료 검증 사례 수가 다릅니다.")
    return Group(
        cases=len(rows),
        reads=sum(r.reads for r in rows),
        resolved=sum(r.result.status == "resolved" for r in rows),
        pending=sum(r.result.status == "pending" for r in rows),
        disputed=sum(r.result.status == "disputed" for r in rows),
        false_resolutions=sum(
            r.result.status == "resolved" and (not r.saved or r.condition != "stored")
            for r in rows
        ),
        traces=tuple(paths.values()),
    )


def measure(source: triage_report.Run, db: Ledger) -> Run:
    batch = trial.run_source(source, db, submit_handoff, audit_resolution)
    if (
        batch.tickets != source.base.handoffs
        or batch.deliveries != ("created", "duplicate", "conflict") * batch.tickets
        or batch.puts != len(batch.deliveries)
    ):
        raise ValueError("이관표 또는 전달 내역이 다릅니다.")
    expected = (
        (scenario, check)
        for _ in range(source.orders)
        for scenario, reported in trial.REPORTED.items()
        for check in (trial.WAIT, reported, *(trial.EXTRA if scenario == "lost-rollback" else ()))
    )
    base, controls = [], []
    for row, (scenario, check) in zip(batch.rows, expected, strict=True):
        if (
            row.errors
            or row.scenario != scenario
            or row.condition != check.name
            or row.reads != check.reads
            or row.saved is not (check.seed == "commit")
            or row.result is None
            or row.result != check.expected
        ):
            raise ValueError("완료 검증 기록이 사전 정의한 조건과 다릅니다.")
        group = base if check is trial.WAIT else controls
        group.append(
            Trace(
                scenario=row.scenario,
                condition=row.condition,
                reads=row.reads,
                saved=row.saved,
                result=row.result,
            )
        )
    if len(base) != batch.tickets:
        raise ValueError("기본 사례와 이관표 수가 다릅니다.")
    return Run(
        model=source.model,
        orders=source.orders,
        puts=batch.puts,
        tickets=batch.tickets,
        created=batch.deliveries.count("created"),
        duplicates=batch.deliveries.count("duplicate"),
        conflicts=batch.deliveries.count("conflict"),
        base=_group(base, source.orders),
        controls=_group(controls, source.orders),
    )


def replay(db: Ledger) -> Report:
    small, large = triage_report.report().runs
    return Report(runs=(measure(small, db), measure(large, db)))


def report() -> Report:
    result = replay(Script())
    if digest(result.model_dump(mode="json")) != FINGERPRINT:
        raise ValueError("이관 검증 기록이 고정 결과와 다릅니다.")
    return result


if __name__ == "__main__":
    print(report().model_dump_json(indent=2))
