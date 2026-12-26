"""Per-case gate evidence for the two frozen cohorts. No incident IDs leave the replay."""

from collections import Counter
from dataclasses import astuple
from typing import Literal, get_args

from rule_replay.experiments import recovery_gate_trial as trial
from rule_replay.experiments.preflight_inputs import Model
from rule_replay.experiments.reconcile_trial import Script
from rule_replay.experiments.recovery_gate import assess_recovery, classify_case
from rule_replay.experiments.recovery_gate_inputs import Assessment, Finding, Goal, Observed
from rule_replay.models import Contract
from rule_replay.policy.document import digest
from rule_replay.release.gate import Decision

FINGERPRINT = "8a37b44836b1dcaacf0aeec299c2878a8df850f40e09dec3efa568b3b9e8293e"
INVALID = ("control", "duplicate-id")


class Evidence(Contract):
    confirmed: bool
    saved: bool
    tickets: int
    finding: Finding


class Change(Contract):
    goal: Goal
    before: Evidence
    after: Evidence


class Result(Contract):
    condition: Literal["base", "swapped", "missed", "no-proof", "no-ticket", "duplicate-ticket"]
    confirmed: int
    saved: int
    tickets: int
    assessment: Assessment
    decision: Decision
    changes: tuple[Change, ...]


class Run(Contract):
    model: Model
    orders: int
    cases: int
    base: Result
    controls: tuple[Result, ...]
    rejected: tuple[Literal["control", "duplicate-id"], ...]


class Report(Contract):
    dataset: Literal["return-recovery-gate-69"] = "return-recovery-gate-69"
    runs: tuple[Run, Run]
    release_evidence: Literal[False] = False


def _evidence(row: Observed, finding: Finding) -> Evidence:
    return Evidence(confirmed=row.confirmed, saved=row.saved, tickets=row.tickets, finding=finding)


def measure(batch: trial.Batch) -> Run:
    variants = trial.variants(batch)
    expected = trial.expectations(batch.orders)
    if set(variants) != set(expected) | set(INVALID) or variants["base"] != batch.rows:
        raise ValueError("심사 조건이 변경됐습니다.")
    for name in INVALID:
        try:
            assess_recovery(batch.targets, variants[name])
        except ValueError:
            continue
        raise ValueError("잘못된 심사 입력을 허용했습니다.")

    results = []
    baseline = {}
    for name, (wanted, status) in expected.items():
        rows = variants[name]
        actual = assess_recovery(batch.targets, rows)
        decision = trial.review(actual)
        if (
            actual != wanted
            or any(type(v) is not int for v in astuple(actual)[:7])
            or decision.status != status
            or "approval" not in decision.reasons
        ):
            raise ValueError("집계 또는 배포 심사가 사전 기준과 다릅니다.")

        by_id = {r.case_id: r for r in rows}
        findings = Counter()
        changes = []
        for target in batch.targets:
            row = by_id[target.case_id]
            evidence = _evidence(row, classify_case(target, row))
            findings[evidence.finding] += 1
            if name == "base":
                baseline[target.case_id] = evidence
            elif evidence != baseline[target.case_id]:
                changes.append(
                    Change(goal=target.goal, before=baseline[target.case_id], after=evidence)
                )
        if any(findings[key] != getattr(actual, key) for key in get_args(Finding)):
            raise ValueError("사건별 판정과 합계가 다릅니다.")
        results.append(
            Result(
                condition=name,
                confirmed=sum(r.confirmed for r in rows),
                saved=sum(r.saved for r in rows),
                tickets=sum(r.tickets for r in rows),
                assessment=actual,
                decision=decision,
                changes=tuple(changes),
            )
        )
    base, *controls = results
    return Run(
        model=batch.model,
        orders=batch.orders,
        cases=len(batch.targets),
        base=base,
        controls=tuple(controls),
        rejected=INVALID,
    )


def project(batches: tuple[trial.Batch, trial.Batch]) -> Report:
    small, large = batches
    result = Report(runs=(measure(small), measure(large)))
    if digest(result.model_dump(mode="json")) != FINGERPRINT:
        raise ValueError("복구 심사 기록이 고정 결과와 다릅니다.")
    return result


def report() -> Report:
    return project(trial.replay(Script()))


if __name__ == "__main__":
    print(report().model_dump_json(indent=2))
