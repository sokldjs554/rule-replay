"""Project verified closure attempts into public counts and one common redacted path."""

from dataclasses import asdict
from typing import Literal

from rule_replay.experiments import handoff_finalize_trial as trial
from rule_replay.experiments.handoff_closure_inputs import Finding, Summary
from rule_replay.experiments.handoff_finalize import finalize_once
from rule_replay.experiments.preflight_inputs import Model
from rule_replay.models import Contract
from rule_replay.policy.document import digest
from rule_replay.release.gate import Decision

OBSERVATIONS = "054e5d48307761c3596e9fa2cb63e92ccba86abe914952e0bf1f10534605d8ac"
FINGERPRINT = "5060f07383bd3d77d2e1aa00929702dc30c406c5843eec069545ed496293600e"


class Path(Contract):
    requested_through: int
    through: int
    action: Literal["recorded", "hold"]
    revision_delta: int
    closed_at: int | None
    reply_lost: bool
    finding: Finding


class Group(Contract):
    condition: str
    attempts: int
    worker_writes: int
    peer_writes: int
    lookups: int
    markers: int
    path: Path | None
    summary: Summary
    decision: Decision


class Run(Contract):
    model: Model
    orders: int
    groups: tuple[Group, ...]


class Report(Contract):
    dataset: Literal["return-handoff-finalize-74"] = "return-handoff-finalize-74"
    runs: tuple[Run, Run]
    release_evidence: Literal[False] = False


def _path(t: trial.Trace) -> Path:
    start, end = t.initial, t.observed
    before, after = start.proof.state, end.proof.state
    if before is None or after is None or t.finding is None:
        raise ValueError("종결 검증 근거가 없습니다.")
    return Path(
        requested_through=start.through,
        through=end.through,
        action=end.latest.action,
        revision_delta=after.revision - before.revision,
        closed_at=end.closed_at,
        reply_lost=t.direct is None,
        finding=t.finding,
    )


def _group(group: trial.Group, orders: int) -> Group:
    traces = group.traces
    paths = {_path(t) for t in traces}
    active = group.condition != "base"
    if (
        group.summary is None
        or group.decision is None
        or len(traces) != (orders if active else 0)
        or len(paths) != int(active)
    ):
        raise ValueError("검증한 사건 수 또는 공통 종결 경로가 다릅니다.")
    return Group(
        condition=group.condition,
        attempts=sum(t.calls.count("close") for t in traces),
        worker_writes=sum(t.worker_writes for t in traces),
        peer_writes=sum(t.peer_writes for t in traces),
        lookups=sum(t.calls.count("lookup") for t in traces),
        markers=sum(t.observed.closed_at is not None for t in traces),
        path=next(iter(paths), None),
        summary=group.summary,
        decision=group.decision,
    )


def _run(run: trial.Run) -> Run:
    return Run(
        model=run.model, orders=run.orders, groups=tuple(_group(g, run.orders) for g in run.groups)
    )


def project(runs: tuple[trial.Run, ...]) -> Report:
    if digest([asdict(r) for r in runs]) != OBSERVATIONS:
        raise ValueError("종결 요청, 원장 또는 저장 상태가 검증 기록과 다릅니다.")
    result = Report(runs=tuple(_run(run) for run in runs))
    if digest(result.model_dump(mode="json")) != FINGERPRINT:
        raise ValueError("종결 결과와 합성 배포 심사가 다릅니다.")
    return result


def report() -> Report:
    return project(trial.replay(finalize=finalize_once))


if __name__ == "__main__":
    print(report().model_dump_json(indent=2))
