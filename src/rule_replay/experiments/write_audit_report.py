"""Verify the committed-row journal, then expose only relative states and actor roles."""

from dataclasses import astuple
from typing import Literal

from rule_replay.experiments import recovery_gate_report, recovery_gate_trial
from rule_replay.experiments import write_audit_trial as trial
from rule_replay.experiments.preflight_inputs import Model, Route
from rule_replay.experiments.reconcile_trial import rival
from rule_replay.experiments.recovery_gate_inputs import Assessment
from rule_replay.experiments.reservation_inputs import Intent, State
from rule_replay.experiments.write_audit import audit_writes, summarize_writes
from rule_replay.experiments.write_audit_inputs import Actor, Audit, Image, Summary
from rule_replay.models import Contract
from rule_replay.policy.document import digest
from rule_replay.release.gate import Decision

FINGERPRINT = "337de4142f66ab46d7942e9eb0ec6095c8e3b1cb4572928bf35950a00e0921ab"
Label = Literal["missing", "empty", "matched", "rival", "advanced", "old"]


class Change(Contract):
    actor: Actor
    target_matches: bool
    before: Label
    after: Label


class Trace(Contract):
    name: str
    approved: bool
    complete: bool
    changes: tuple[Change, ...]
    final: Label
    audit: Audit


class Group(Contract):
    summary: Summary
    decision: Decision
    traces: tuple[Trace, ...]


class Run(Contract):
    model: Model
    orders: int
    base: Group


class Report(Contract):
    dataset: Literal["return-write-audit-70"] = "return-write-audit-70"
    runs: tuple[Run, Run]
    controls: Group
    release_evidence: Literal[False] = False


def _label(item: Intent, image: Image | None) -> Label:
    if image is None:
        return "missing"
    if image.state == State(item.revision, None):
        return "empty"
    if image.state == State(item.revision + 1, item.key):
        return "matched"
    if image.state == State(item.revision + 1, rival(item)):
        return "rival"
    raise ValueError("예상하지 못한 변경 전후 상태입니다.")


def _trace(sample: trial.Sample, expected: Audit) -> Trace:
    trail = sample.trail
    result = audit_writes(trail)
    if result != expected or any(type(x) is not int for x in astuple(result)[:3]):
        raise ValueError("사건별 변경 감사 결과가 사전 기준과 다릅니다.")
    item = trail.intent
    changes = tuple(
        Change(
            actor=e.actor,
            target_matches=all(
                img.binding == item.binding for img in (e.before, e.after) if img is not None
            ),
            before=_label(item, e.before),
            after=_label(item, e.after),
        )
        for e in trail.events
    )
    return Trace(
        name=sample.name,
        approved=item.route == Route("승인", "verified"),
        complete=trail.complete,
        changes=changes,
        final={"rollback": "empty", "commit": "matched"}.get(sample.final, sample.final),
        audit=result,
    )


def _group(
    samples: tuple[trial.Sample, ...],
    expected: dict[str, Audit],
    totals: Summary,
    assessment: Assessment,
) -> Group:
    if len(samples) != totals.cases or tuple(s.name for s in samples) != tuple(expected) * (
        totals.cases // len(expected)
    ):
        raise ValueError("사건 구성 또는 순서가 다릅니다.")
    paths = {}
    for sample in samples:
        trace = _trace(sample, expected[sample.name])
        if paths.setdefault(sample.name, trace) != trace:
            raise ValueError("주문별 변경 경로가 다릅니다.")
    summary = summarize_writes(tuple(s.trail for s in samples))
    if summary != totals or any(type(x) is not int for x in astuple(summary)[:6]):
        raise ValueError("행 변경 수 또는 사건 집계가 사전 기준과 다릅니다.")
    decision = recovery_gate_trial.review(assessment, forbidden_write=summary.forbidden_write)
    if decision.status not in ("block", "hold") or "approval" not in decision.reasons:
        raise ValueError("합성 자료로 배포를 승인할 수 없습니다.")
    return Group(summary=summary, decision=decision, traces=tuple(paths.values()))


def project(replay: trial.Replay) -> Report:
    if digest(replay.source.model_dump(mode="json")) != recovery_gate_report.FINGERPRINT:
        raise ValueError("실습 69의 심사 기록이 다릅니다.")
    runs = []
    for batch, src in zip(replay.batches, replay.source.runs, strict=True):
        n = batch.orders
        if (batch.model, n, 14 * n) != (src.model, src.orders, src.cases):
            raise ValueError("기본 주문 묶음이 다릅니다.")
        base = _group(
            batch.samples,
            trial.BASE,
            Summary(14 * n, 4 * n, 2 * n, 0, 0, 0, "ok"),
            src.base.assessment,
        )
        runs.append(Run(model=batch.model, orders=n, base=base))
    # Run the shared controls once, varying only forbidden_write in the first baseline.
    controls = _group(
        replay.controls,
        trial.CONTROLS,
        trial.CONTROL_SUMMARY,
        replay.source.runs[0].base.assessment,
    )
    result = Report(runs=tuple(runs), controls=controls)
    if digest(result.model_dump(mode="json")) != FINGERPRINT:
        raise ValueError("원장 변경 감사 기록이 고정 결과와 다릅니다.")
    return result


def report() -> Report:
    return project(trial.replay())


if __name__ == "__main__":
    print(report().model_dump_json(indent=2))
