"""Validate each handoff before publishing a common path without identifiers or ticket values."""

from collections import Counter
from dataclasses import asdict, astuple
from typing import Literal

from rule_replay.experiments import handoff_closure_trial as trial
from rule_replay.experiments import handoff_trial
from rule_replay.experiments.handoff_closure import resolve_history, summarize_closures
from rule_replay.experiments.handoff_closure_inputs import Finding, Outcome, Summary
from rule_replay.experiments.preflight_inputs import Model
from rule_replay.models import Contract
from rule_replay.policy.document import digest
from rule_replay.release.gate import Decision

INPUTS = "1bf0a638ca4ce44a536f78fca3c998e1b475a5ca42c9d4047f8a339dacaba8a3"
FINGERPRINT = "24e3807fee91f30cb88c2df20c31e3796cf41db008982316aefb59ec8d9488a1"


class Delivery(Contract):
    seq: int
    action: Literal["recorded", "hold"]


class Path(Contract):
    scenario: str
    through: int
    deliveries: tuple[Delivery, ...]
    late_writes: int
    claimed: bool
    reads: int
    finding: Finding


class Group(Contract):
    condition: str
    summary: Summary
    decision: Decision
    reads: int
    claims: int
    deliveries: int
    paths: tuple[Path, ...]


class Run(Contract):
    model: Model
    orders: int
    groups: tuple[Group, ...]


class Report(Contract):
    dataset: Literal["return-handoff-closure-72"] = "return-handoff-closure-72"
    runs: tuple[Run, Run]
    release_evidence: Literal[False] = False


def _inspect(sample, condition, resolve):
    expected, reads = trial.expected(condition, sample.scenario)
    calls = 0

    def read():
        nonlocal calls
        calls += 1
        if calls > 1:
            raise ValueError("한 사건에서 원장을 두 번 조회했습니다.")
        return sample.proof

    history = sample.history
    actual = resolve(history, read)
    if not isinstance(actual, Finding) or actual != expected or calls != reads:
        raise ValueError(f"{condition} / {sample.scenario} 기대 판정 {expected}, 조회 {reads}회")
    return Path(
        scenario=sample.scenario,
        through=history.through,
        deliveries=tuple(Delivery(seq=u.seq, action=u.notice.action) for u in history.updates),
        late_writes=sample.late_writes,
        claimed=sample.claimed,
        reads=calls,
        finding=actual,
    )


def measure(
    batch: trial.Batch, condition: str, resolve=resolve_history, summarize=summarize_closures
) -> Group:
    samples = batch.groups[condition]
    if Counter(s.scenario for s in samples) != {k: batch.orders for k in handoff_trial.REPORTED}:
        raise ValueError("이관 사건 구성이 다릅니다.")
    rows = []
    common = {}
    reads = claims = deliveries = 0
    for sample in samples:
        path = _inspect(sample, condition, resolve)
        if common.setdefault(sample.scenario, path) != path:
            raise ValueError("주문별 이관 판정 경로가 다릅니다.")
        rows.append(Outcome(sample.history.event.incident, sample.claimed, path.finding.status))
        reads += path.reads
        claims += int(path.claimed)
        deliveries += len(path.deliveries)
    result = summarize(batch.roster, tuple(rows))
    target = trial.totals(batch.orders)[condition]
    if (
        not isinstance(result, Summary)
        or result != target
        or any(type(n) is not int for n in astuple(result)[:6])
        or type(result.complete) is not bool
    ):
        raise ValueError(f"{condition} 집계 불일치. 기대값 {target}")
    decision = trial.review(batch, result)
    status = "block" if condition in ("reopened", "reported") else "hold"
    if (
        decision.status != status
        or "approval" not in decision.reasons
        or "incomplete" not in decision.reasons
    ):
        raise ValueError("합성 심사 결과가 다릅니다.")
    return Group(
        condition=condition,
        summary=result,
        decision=decision,
        reads=reads,
        claims=claims,
        deliveries=deliveries,
        paths=tuple(common[name] for name in handoff_trial.REPORTED),
    )


def project(batches: tuple[trial.Batch, trial.Batch]) -> Report:
    if digest([asdict(b) for b in batches]) != INPUTS:
        raise ValueError("이관 명단 또는 보고 이력이 고정 입력과 다릅니다.")
    runs = tuple(
        Run(model=b.model, orders=b.orders, groups=tuple(measure(b, c) for c in trial.CONDITIONS))
        for b in batches
    )
    result = Report(runs=runs)
    if digest(result.model_dump(mode="json")) != FINGERPRINT:
        raise ValueError("이관 종결 결과가 고정 기록과 다릅니다.")
    return result


def report() -> Report:
    return project(trial.replay())


if __name__ == "__main__":
    print(report().model_dump_json(indent=2))
