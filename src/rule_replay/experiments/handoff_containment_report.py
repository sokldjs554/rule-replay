"""Publish rollback decisions and independently read outcomes from disposable SQL stores."""

from dataclasses import asdict
from typing import Literal

from rule_replay.experiments import handoff_containment_trial as trial
from rule_replay.experiments.handoff_containment import recover_once
from rule_replay.experiments.handoff_containment_inputs import Attempt
from rule_replay.experiments.reconcile_pg import Postgres
from rule_replay.models import Contract
from rule_replay.policy.document import digest

OBSERVATIONS = "cd96ed2a1dbb5c1dff398fa3c31ee7b27bfe78f31b15133ee4f98445773f77e3"
FINGERPRINT = "eb4cf8ed8dba5c556a9df6e13b2a57a8f91f9b720c421aceafbdeb620330a3b8"


class State(Contract):
    generation: int
    revision: int
    percent: int


class Result(Contract):
    group: Literal["original", "monitor", "race"]
    condition: str
    slots: tuple[int, ...]
    attempt: Attempt
    calls: int
    writes: int
    final: State
    cleared: bool


class Report(Contract):
    dataset: Literal["return-handoff-containment-79"] = "return-handoff-containment-79"
    controls: tuple[Result, ...]
    release_evidence: Literal[False] = False


def _result(case: trial.Case, pg: Postgres | None) -> Result:
    observed = trial.check(case, recover_once, pg)
    r = observed.final
    return Result(
        group=case.group,
        condition=case.name,
        slots=tuple(s.slot for s in case.review.samples),
        attempt=observed.attempt,
        calls=observed.calls,
        writes=observed.writes,
        final=State(generation=r.generation, revision=r.revision, percent=r.percent),
        cleared=observed.cleared,
    )


def project(cases: tuple[trial.Case, ...], pg: Postgres | None = None) -> Report:
    if digest([asdict(c) for c in cases]) != OBSERVATIONS:
        raise ValueError("복구 대상 또는 관측 자료가 다릅니다.")
    result = Report(controls=tuple(_result(c, pg) for c in cases))
    if digest(result.model_dump(mode="json")) != FINGERPRINT:
        raise ValueError("복구 판정 또는 독립 조회 결과가 다릅니다.")
    return result


def report() -> Report:
    return project(trial.scenarios())


if __name__ == "__main__":
    print(report().model_dump_json(indent=2))
