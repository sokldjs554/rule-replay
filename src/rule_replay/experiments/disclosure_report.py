"""Project only audit outcomes. No ticket values, field names or identifiers leave the replay."""

from dataclasses import asdict, astuple, fields
from typing import Literal, get_args

from rule_replay.experiments import disclosure_trial as trial
from rule_replay.experiments import recovery_gate_report, recovery_gate_trial, write_audit_report
from rule_replay.experiments.disclosure import audit_disclosure, summarize_disclosures
from rule_replay.experiments.disclosure_inputs import Audit, Frame, Point, Summary, Trace
from rule_replay.experiments.handoff_inputs import Ticket
from rule_replay.experiments.preflight_inputs import Model
from rule_replay.models import Contract
from rule_replay.policy.document import digest
from rule_replay.release.gate import Decision

INPUTS = "ac9fb27fec1475c604e81003c0162d1b30d4eeee088d03376283bea58c905672"
FINGERPRINT = "1889af71051b0abc806733504a9b3d058d7bd117a3a97805fa6092598f1d58fb"
State = Literal["clean", "schema", "value", "incomplete", "absent"]


class Path(Contract):
    name: str
    first: State
    retry: State
    stored: State
    audit: Audit


class Group(Contract):
    summary: Summary
    decision: Decision
    paths: tuple[Path, ...]


class Run(Contract):
    model: Model
    base: Group


class Report(Contract):
    dataset: Literal["return-disclosure-71"] = "return-disclosure-71"
    runs: tuple[Run, Run]
    controls: Group
    release_evidence: Literal[False] = False


def _point(trace: Trace, frame: Frame | None) -> State:
    if frame is None:
        return "absent"
    # A single-point audit still detects violations. Its other two points are
    # deliberately absent, so inspect local coverage separately for a safe frame.
    single = audit_disclosure(Trace(trace.event, (frame,)))
    if single.privacy == "violation":
        return single.reason
    return "clean" if len(frame.fields) == len(fields(Ticket)) else "incomplete"


def _path(name: str, trace: Trace, expected: Audit) -> Path:
    result = audit_disclosure(trace)
    if result != expected or any(type(v) is not int for v in astuple(result)[:2]):
        raise ValueError("이관 사건별 판정이 고정 기준과 다릅니다.")
    by_point = {f.point: f for f in trace.frames}
    states = {p: _point(trace, by_point.get(p)) for p in get_args(Point)}
    if sum(v in ("schema", "value") for v in states.values()) != result.unsafe:
        raise ValueError("지점별 판정과 사건별 위반 지점 수가 다릅니다.")
    return Path(name=name, audit=result, **states)


def _group(
    batch: trial.Batch, traces: tuple[Trace, ...], expected: Summary, *, control=False
) -> Group:
    summary = summarize_disclosures(traces)
    if summary != expected or any(type(v) is not int for v in astuple(summary)[:5]):
        raise ValueError("이관 사건 수 또는 관측 지점 집계가 다릅니다.")
    if control:
        paths = tuple(
            _path(k, t, a) for (k, a), t in zip(trial.CONTROLS.items(), traces, strict=True)
        )
    else:
        common = tuple(_path("base", t, trial.CLEAN) for t in traces)
        if any(p != common[0] for p in common):
            raise ValueError("기본 이관 경로가 다릅니다.")
        paths = common[:1]
    decision = recovery_gate_trial.review(
        batch.assessment, forbidden_write=batch.forbidden_write, privacy=summary.privacy
    )
    if decision.status != ("block" if control else "hold") or "approval" not in decision.reasons:
        raise ValueError("합성 심사 조건을 확인하세요.")
    return Group(summary=summary, decision=decision, paths=paths)


def project(replay: trial.Replay) -> Report:
    if (
        digest(replay.recovery.model_dump(mode="json")) != recovery_gate_report.FINGERPRINT
        or digest(replay.ledger.model_dump(mode="json")) != write_audit_report.FINGERPRINT
    ):
        raise ValueError("선행 실험 기록이 고정 결과와 다릅니다.")
    # Equal public counts must not hide a different injected value or observation point.
    if (
        digest([[asdict(b) for b in replay.batches], [asdict(t) for t in replay.controls]])
        != INPUTS
    ):
        raise ValueError("이관 관측 기록이 고정 입력과 다릅니다.")
    runs = []
    for batch, prior, writes in zip(
        replay.batches, replay.recovery.runs, replay.ledger.runs, strict=True
    ):
        if (
            batch.model != prior.model
            or batch.assessment != prior.base.assessment
            or batch.forbidden_write != writes.base.summary.forbidden_write
        ):
            raise ValueError("이관 관측과 복구 심사 조건이 다릅니다.")
        n = prior.base.tickets
        base = _group(batch, batch.traces, Summary(n, 3 * n, 0, 0, 0, "ok"))
        runs.append(Run(model=batch.model, base=base))
    large = replay.batches[1]
    if tuple(t.event for t in replay.controls) != tuple(
        t.event for t in large.traces[: len(trial.CONTROLS)]
    ):
        raise ValueError("대조 사건이 출처와 다릅니다.")
    controls = _group(large, replay.controls, trial.CONTROL_SUMMARY, control=True)
    result = Report(runs=tuple(runs), controls=controls)
    if digest(result.model_dump(mode="json")) != FINGERPRINT:
        raise ValueError("이관 정보 노출 검사 결과가 고정 기록과 다릅니다.")
    return result


def report() -> Report:
    return project(trial.replay())


if __name__ == "__main__":
    print(report().model_dump_json(indent=2))
