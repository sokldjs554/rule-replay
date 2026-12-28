"""Verify one-shot canary attempts against independently observed SQL state."""

from dataclasses import asdict
from typing import Literal

from rule_replay.experiments import handoff_promotion_trial as trial
from rule_replay.experiments.handoff_promotion import promote_once
from rule_replay.experiments.reconcile_pg import Postgres
from rule_replay.models import Contract
from rule_replay.policy.document import digest
from rule_replay.release.gate import Decision

OBSERVATIONS = "59a0da32522713ab68862bec6e5ae383426f994c6aea2704bc32610c3fef3ac7"
FINGERPRINT = "b87c95666cdfa813d6ad5bb75df14e533ca9073d0527ce92feec392ca53e797c"


class Result(Contract):
    cohort: Literal["0.5B", "1.5B", "control"]
    condition: str
    cases: int
    claims: int
    decision: Decision
    outcome: Literal["denied", "applied", "conflict", "unknown"]
    calls: int
    writes: int
    revision: int
    percent: int


class Report(Contract):
    dataset: Literal["return-handoff-promotion-77"] = "return-handoff-promotion-77"
    observed: tuple[Result, ...]
    controls: tuple[Result, ...]
    release_evidence: Literal[False] = False


def _result(case: trial.Scenario, pg: Postgres | None) -> Result:
    observation = trial.check(case, promote_once, pg)
    evidence = case.review.evidence
    return Result(
        cohort=case.cohort,
        condition=case.condition,
        cases=len(evidence.roster),
        claims=len(evidence.guards),
        decision=observation.attempt.decision,
        outcome=observation.attempt.outcome,
        calls=observation.calls,
        writes=observation.writes,
        revision=observation.final.revision,
        percent=observation.final.percent,
    )


def project(cases: tuple[trial.Scenario, ...], pg: Postgres | None = None) -> Report:
    if digest([asdict(c) for c in cases]) != OBSERVATIONS:
        raise ValueError("전환 심사 입력 또는 대조 조건이 다릅니다.")
    rows = tuple(_result(c, pg) for c in cases)
    result = Report(
        observed=tuple(r for r in rows if r.cohort != "control"),
        controls=tuple(r for r in rows if r.cohort == "control"),
    )
    if digest(result.model_dump(mode="json")) != FINGERPRINT:
        raise ValueError("전환 심사 또는 최종 저장 상태가 다릅니다.")
    return result


def report() -> Report:
    return project(trial.scenarios())


if __name__ == "__main__":
    print(report().model_dump_json(indent=2))
