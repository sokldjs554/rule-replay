"""Verify lost-reply attribution while keeping the resolver blind to the SQL outcome."""

from dataclasses import asdict
from typing import Literal

from rule_replay.experiments import handoff_attribution_trial as trial
from rule_replay.experiments.handoff_attribution import resolve_once
from rule_replay.experiments.handoff_attribution_inputs import Attribution
from rule_replay.models import Contract
from rule_replay.policy.document import digest

OBSERVATIONS = "0180ada9403146c775ddb9adb4db26a00c5328e7fd01bd86af0f722d53593b9e"
FINGERPRINT = "85af5ed61c2259a12449323e64ade4fcf39af9827af7e9061ff2486df65997fe"


class State(Contract):
    revision: int
    percent: int


class Observation(State):
    source: Literal["primary", "replica"]
    has_receipt: bool


class Result(Contract):
    condition: str
    observed: Observation | None
    attribution: Attribution
    stored: State
    writes: int


class Report(Contract):
    dataset: Literal["return-handoff-attribution-78"] = "return-handoff-attribution-78"
    controls: tuple[Result, ...]
    release_evidence: Literal[False] = False


def _result(case: trial.Case) -> Result:
    decision = trial.check(case, resolve_once)
    view = case.observed
    stored = case.stored.current
    observed = None
    if view is not None:
        observed = Observation(
            source=view.source,
            revision=view.current.revision,
            percent=view.current.percent,
            has_receipt=view.receipt is not None,
        )
    return Result(
        condition=case.condition,
        observed=observed,
        attribution=decision,
        stored=State(revision=stored.revision, percent=stored.percent),
        writes=case.writes,
    )


def project(cases: tuple[trial.Case, ...]) -> Report:
    if digest([asdict(c) for c in cases]) != OBSERVATIONS:
        raise ValueError("최초 요청, 조회 입력 또는 독립 저장 기록이 다릅니다.")
    result = Report(controls=tuple(_result(c) for c in cases))
    if digest(result.model_dump(mode="json")) != FINGERPRINT:
        raise ValueError("전환 저장 주체 또는 개정 판정이 다릅니다.")
    return result


def report() -> Report:
    return project(trial.scenarios())


if __name__ == "__main__":
    print(report().model_dump_json(indent=2))
