"""Publish aggregate decisions and a common, identifier-free read sequence per group."""

from dataclasses import asdict
from typing import Literal

from rule_replay.experiments import handoff_snapshot_trial as trial
from rule_replay.experiments.handoff_closure_inputs import Finding, Summary
from rule_replay.experiments.handoff_snapshot import audit_snapshot
from rule_replay.experiments.preflight_inputs import Model
from rule_replay.models import Contract
from rule_replay.policy.document import digest
from rule_replay.release.gate import Decision

OBSERVATIONS = "ce4951d4b01d6a7bb8b7af1eb1ef15cd65837c491c21703b5ea7f4e05b60a740"
FINGERPRINT = "bbbc4271015f9adf0127a69a5cded189ab8a2c3dfae57d8300e729e04a3d894f"


class Path(Contract):
    stamps: tuple[int, ...]
    through: tuple[int, ...]
    closed_at: tuple[int | None, ...]
    revision_deltas: tuple[int, ...]
    finding: Finding


class Group(Contract):
    condition: str
    ticket_reads: int
    order_reads: int
    markers: int
    path: Path | None
    summary: Summary
    decision: Decision


class Run(Contract):
    model: Model
    orders: int
    groups: tuple[Group, ...]


class Report(Contract):
    dataset: Literal["return-handoff-snapshot-75"] = "return-handoff-snapshot-75"
    runs: tuple[Run, Run]
    release_evidence: Literal[False] = False


def _path(case: trial.Capture, finding: Finding) -> Path:
    deltas = []
    for proof in case.proofs:
        if proof.state is None or proof.state.owner != case.guard.owner:
            raise ValueError("원장 버전 비교에 필요한 접수 기록이 없습니다.")
        deltas.append(proof.state.revision - case.guard.revision)
    return Path(
        stamps=tuple(h.stamp for h in case.heads),
        through=tuple(h.through for h in case.heads),
        closed_at=tuple(h.closed_at for h in case.heads),
        revision_deltas=tuple(deltas),
        finding=finding,
    )


def _group(batch: trial.Batch, name: str) -> Group:
    cases = batch.groups[name]
    findings, summary, decision = trial.evaluate(batch, name, audit_snapshot)
    paths = {_path(case, finding) for case, finding in zip(cases, findings, strict=True)}
    if len(paths) != int(name != "base"):
        raise ValueError("사건별 조회 순서 또는 판정이 다릅니다.")
    return Group(
        condition=name,
        ticket_reads=sum(len(c.heads) for c in cases),
        order_reads=sum(len(c.proofs) for c in cases),
        markers=sum(c.heads[-1].closed_at is not None for c in cases),
        path=next(iter(paths), None),
        summary=summary,
        decision=decision,
    )


def _run(batch: trial.Batch) -> Run:
    return Run(
        model=batch.source.model,
        orders=batch.source.orders,
        groups=tuple(_group(batch, name) for name in batch.groups),
    )


def project(batches: tuple[trial.Batch, ...]) -> Report:
    if digest([asdict(b) for b in batches]) != OBSERVATIONS:
        raise ValueError("이관표 또는 원장 조회 기록이 다릅니다.")
    result = Report(runs=tuple(_run(b) for b in batches))
    if digest(result.model_dump(mode="json")) != FINGERPRINT:
        raise ValueError("시점 대조 결과 또는 합성 배포 심사가 다릅니다.")
    return result


def report() -> Report:
    return project(trial.replay())


if __name__ == "__main__":
    print(report().model_dump_json(indent=2))
