"""Separate what recovery could see from the independent final ledger observation."""

from typing import Literal

from rule_replay.experiments import reconcile_trial as trial
from rule_replay.experiments.preflight_inputs import Model
from rule_replay.experiments.reconcile import recover
from rule_replay.experiments.reconcile_inputs import Decision
from rule_replay.experiments.reservation_inputs import Intent, State
from rule_replay.models import Contract
from rule_replay.policy.document import digest

FINGERPRINT = "179f7d885d8e699b3ec3f99caf291747c90dd7f30360690d4af5dc897a2d9d74"
Ledger = Literal["empty", "mine", "rival", "advanced", "old", "missing"]


class Trace(Contract):
    scenario: str
    reads: tuple[Ledger | Literal["locked", "timeout"], ...]
    reply: Literal["returned", "timeout"] | None
    decision: Decision
    final: Ledger
    writes: int


class Result(Contract):
    model: Model
    orders: int
    attempts: int
    confirmed: int
    review: int
    retries: int
    writes: int
    saved_in_review: int
    traces: tuple[Trace, ...]


class Report(Contract):
    dataset: Literal["return-reconcile-65"] = "return-reconcile-65"
    runs: tuple[Result, Result]
    release_evidence: Literal[False] = False


def _label(item: Intent, state: State | None) -> Ledger:
    # Never expose a binding, key or raw order in the aggregate.
    if state is None:
        return "missing"
    labels = {
        State(item.revision, None): "empty",
        State(item.revision + 1, None): "advanced",
        State(item.revision + 1, item.key): "mine",
        State(item.revision + 1, trial.rival(item)): "rival",
        State(item.revision + 2, item.key): "old",
    }
    if state not in labels:
        raise ValueError("알 수 없는 원장 상태입니다.")
    return labels[state]


def measure(model: Model, batch: tuple[Intent, ...], transport: trial.Transport) -> Result:
    rows = trial.replay(batch, transport, recover)
    if len(rows) != len(batch) * len(trial.CASES):
        raise ValueError("복구 기록 수가 다릅니다.")
    traces = {}
    saved = 0
    for index, row in enumerate(rows):
        order, position = divmod(index, len(trial.CASES))
        item = batch[order]
        case = trial.CASES[position]
        if (
            row.errors
            or row.scenario != case.name
            or row.calls != case.calls
            or row.result != case.expected
        ):
            raise ValueError("검증되지 않은 복구 결과입니다.")
        trace = Trace(
            scenario=row.scenario,
            reads=tuple(
                value if isinstance(value, str) else _label(item, value) for value in row.reads
            ),
            reply=row.reply,
            decision=row.result,
            final=_label(item, row.final),
            writes=row.writes,
        )
        if traces.setdefault(row.scenario, trace) != trace:
            raise ValueError("주문별 복구 경로가 다릅니다.")
        saved += trace.final == "mine" and row.result.action == "review"
    return Result(
        model=model,
        orders=len(batch),
        attempts=len(rows),
        confirmed=sum(r.result.action == "confirm" for r in rows),
        review=sum(r.result.action == "review" for r in rows),
        retries=sum(r.calls.count("retry") for r in rows),
        writes=sum(r.writes for r in rows),
        saved_in_review=saved,
        traces=tuple(traces.values()),
    )


def replay(transport: trial.Transport) -> Report:
    return Report(
        runs=(
            measure("0.5B", trial.requests("0.5B"), transport),
            measure("1.5B", trial.requests("1.5B"), transport),
        )
    )


def report() -> Report:
    result = replay(trial.Script())
    if digest(result.model_dump(mode="json")) != FINGERPRINT:
        raise ValueError("복구 검증 기록이 고정 결과와 다릅니다.")
    return result


if __name__ == "__main__":
    print(report().model_dump_json(indent=2))
