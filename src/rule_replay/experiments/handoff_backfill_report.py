"""Publish only aggregate counts and the common retry path from the verified replay."""

from dataclasses import asdict
from typing import Literal

from rule_replay.experiments import handoff_backfill_trial as trial
from rule_replay.experiments.handoff_backfill import restore_gap
from rule_replay.experiments.handoff_closure_inputs import Finding, Summary, Update
from rule_replay.experiments.handoff_closure_report import Delivery
from rule_replay.experiments.handoff_closure_trial import TARGET
from rule_replay.experiments.preflight_inputs import Model
from rule_replay.models import Contract
from rule_replay.policy.document import digest
from rule_replay.release.gate import Decision

INPUTS = "371ac3588e538afc12c2ad31298f5b267a0bc1198e01e8cffea0cf77606ca691"
FINGERPRINT = "9887a07a4d8cd9104794fce3c59f9e45d2e2a92388fcd09398a11244fd2d812e"


class Trace(Contract):
    through: int
    deliveries: tuple[Delivery, ...]
    requested: tuple[int, ...]
    source_through: int | None
    returned: tuple[Delivery, ...]
    claimed: bool
    late_writes: int
    finding: Finding


class Group(Contract):
    condition: str
    summary: Summary
    decision: Decision
    fetches: int
    reads: int
    trace: Trace


class Run(Contract):
    model: Model
    orders: int
    groups: tuple[Group, ...]


class Report(Contract):
    dataset: Literal["return-handoff-backfill-73"] = "return-handoff-backfill-73"
    runs: tuple[Run, Run]
    release_evidence: Literal[False] = False


def _events(updates: tuple[Update, ...]) -> tuple[Delivery, ...]:
    return tuple(Delivery(seq=u.seq, action=u.notice.action) for u in updates)


def _trace(case: trial.Case, observation: trial.Observation) -> Trace:
    sample, patch = case.sample, case.response
    return Trace(
        through=sample.history.through,
        deliveries=_events(sample.history.updates),
        requested=observation.requested,
        source_through=patch.through if patch else None,
        returned=_events(patch.updates) if patch else (),
        claimed=sample.claimed,
        late_writes=sample.late_writes,
        finding=observation.finding,
    )


def _group(batch: trial.Batch, condition: str) -> Group:
    summary, decision, checked = trial.measure(batch, condition, restore_gap)
    traces = [
        _trace(case, obs)
        for case, obs in zip(batch.groups[condition], checked, strict=True)
        if case.sample.scenario == TARGET
    ]
    if len(traces) != batch.source.orders or len(set(traces)) != 1:
        raise ValueError("재시도 후 롤백된 사건의 조회 경로가 다릅니다.")
    return Group(
        condition=condition,
        summary=summary,
        decision=decision,
        fetches=sum(bool(o.requested) for o in checked),
        reads=sum(o.reads for o in checked),
        trace=traces[0],
    )


def _run(batch: trial.Batch) -> Run:
    return Run(
        model=batch.source.model,
        orders=batch.source.orders,
        groups=tuple(_group(batch, c) for c in trial.CONDITIONS),
    )


def project(batches: tuple[trial.Batch, trial.Batch]) -> Report:
    if digest([asdict(b) for b in batches]) != INPUTS:
        raise ValueError("실습 73의 고정 이관 이력과 보관소 응답을 확인하세요.")
    result = Report(runs=tuple(_run(b) for b in batches))
    if digest(result.model_dump(mode="json")) != FINGERPRINT:
        raise ValueError("누락 복원 판정과 배포 심사 기록이 다릅니다.")
    return result


def report() -> Report:
    return project(trial.replay())


if __name__ == "__main__":
    print(report().model_dump_json(indent=2))
