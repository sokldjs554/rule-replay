"""Public, replay-only projection. No binding, order text, absolute time or live model."""

from typing import Literal

from rule_replay.experiments import preflight_trial
from rule_replay.experiments.preflight import audit_preflight, preflight
from rule_replay.experiments.preflight_inputs import (
    FAULTS,
    Audit,
    Control,
    Model,
    Run,
    Usage,
)
from rule_replay.models import Contract
from rule_replay.policy.document import digest

FINGERPRINT = "4d787192fe7646b9ef781b063dbb5f282ffed4af1887b8cdfac023f9a0ac51ac"


class Retry(Contract):
    seconds_before: int
    usage: Usage
    observed: Run
    controls: tuple[Control, ...]


class Result(Contract):
    model: Model
    audit: Audit
    retries: tuple[Retry, ...]


class Report(Contract):
    dataset: Literal["ledger-preflight-63"] = "ledger-preflight-63"
    runs: tuple[Result, Result]
    release_evidence: Literal[False] = False


def _run(model: Model) -> Result:
    results = preflight_trial.replay_details(model, preflight)
    audit = audit_preflight(tuple(row for _, row in results))
    retries = []
    for case, row in results:
        if row.retry is None:
            continue
        facts = case.first.facts
        if row.binding != case.first.binding or facts.unit != "seconds":
            raise ValueError("원장 조회와 신청 조건을 연결할 수 없습니다.")
        indexed = {item.fault: item for item in row.controls}
        retries.append(
            Retry(
                seconds_before=facts.limit - facts.elapsed,
                usage=row.retry,
                observed=row.observed,
                controls=tuple(indexed[key] for key in FAULTS),
            )
        )
    return Result(
        model=model, audit=audit, retries=tuple(sorted(retries, key=lambda r: r.seconds_before))
    )


def replay() -> Report:
    return Report(runs=(_run("0.5B"), _run("1.5B")))


def report() -> Report:
    result = replay()
    if digest(result.model_dump(mode="json")) != FINGERPRINT:
        raise ValueError("원장 확인 결과가 고정 기록과 다릅니다.")
    return result


if __name__ == "__main__":
    print(report().model_dump_json(indent=2))
