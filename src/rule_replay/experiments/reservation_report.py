"""Verified, anonymized transitions from the fixed two-connection return sandbox."""

from typing import Literal

from rule_replay.experiments import reservation_trial
from rule_replay.experiments.preflight_inputs import Model
from rule_replay.experiments.reservation import audit_reservations, reserve
from rule_replay.experiments.reservation_inputs import Audit, State, Status
from rule_replay.models import Contract
from rule_replay.policy.document import digest

FINGERPRINT = "898307578271c7cf660c7751c26a1eba0910e8d2779e0c90ba008648fd59a74a"
Label = Literal["A", "B"]


class Snapshot(Contract):
    revision: int
    owner: Label | None


class Step(Contract):
    request: Label
    expected: Status
    actual: Status
    before: Snapshot | None
    after: Snapshot | None
    writes: int


class Trace(Contract):
    scenario: str
    steps: tuple[Step, ...]


class Result(Contract):
    model: Model
    orders: int
    scenarios: int
    writes: int
    audit: Audit
    traces: tuple[Trace, ...]


class Report(Contract):
    dataset: Literal["reservation-64"] = "reservation-64"
    runs: tuple[Result, Result]
    release_evidence: Literal[False] = False


def _run(model: Model) -> Result:
    schedule = reservation_trial.plan(model)
    rows = reservation_trial.run(schedule, reserve)
    audit = audit_reservations(rows)
    if audit.decision != "consistent" or audit.release_evidence:
        raise ValueError("접수 검증에 실패했습니다.")
    # The first duel for each order identifies both keys without publishing either.
    names = {}
    for case in schedule:
        if case.name == "a-first":
            first, other, _ = case.steps
            names[first.intent.binding] = {first.intent.key: "A", other.intent.key: "B"}

    def snapshot(binding: str, state: State | None) -> Snapshot | None:
        if state is None:
            return None
        label = None if state.owner is None else names[binding][state.owner]
        return Snapshot(revision=state.revision, owner=label)

    grouped = {}
    seen = set()
    cursor = 0
    for index, case in enumerate(schedule):
        binding = case.steps[0].intent.binding
        key = (binding, case.name)
        if key in seen:
            raise ValueError("중복 접수 시나리오입니다.")
        seen.add(key)
        steps = []
        for step in case.steps:
            if cursor >= len(rows):
                raise ValueError("접수 기록이 누락됐습니다.")
            row = rows[cursor]
            cursor += 1
            if (
                row.intent != step.intent
                or row.expected != step.expected
                or row.event != f"{index}/{case.name}/{step.name}"
            ):
                raise ValueError("접수 기록 순서가 다릅니다.")
            steps.append(
                Step(
                    request=names[binding][row.intent.key],
                    expected=row.expected,
                    actual=row.actual,
                    before=snapshot(binding, row.before),
                    after=snapshot(binding, row.after),
                    writes=row.writes,
                )
            )
        trace = Trace(scenario=case.name, steps=tuple(steps))
        if grouped.setdefault(case.name, trace) != trace:
            raise ValueError("주문별 상태 전이가 다릅니다.")
    if cursor != len(rows) or len(seen) != len(names) * len(grouped):
        raise ValueError("접수 기록 수가 다릅니다.")
    return Result(
        model=model,
        orders=len(names),
        scenarios=len(schedule),
        writes=sum(row.writes for row in rows),
        audit=audit,
        traces=tuple(grouped.values()),
    )


def replay() -> Report:
    return Report(runs=(_run("0.5B"), _run("1.5B")))


def report() -> Report:
    try:
        result = replay()
    except KeyError as exc:
        raise ValueError("알 수 없는 주문 또는 접수 키입니다.") from exc
    if digest(result.model_dump(mode="json")) != FINGERPRINT:
        raise ValueError("접수 실험 결과가 고정 기록과 다릅니다.")
    return result


if __name__ == "__main__":
    print(report().model_dump_json(indent=2))
