"""Public development replay. The answer key enters only after both models are checked."""

import json
from typing import Literal

from rule_replay import store
from rule_replay.experiments.policy_focus import WindowFacts
from rule_replay.experiments.safeguard import audit_safeguards, check_prediction
from rule_replay.experiments.safeguard_inputs import Audit, Batch, Reason, Replay, replay
from rule_replay.models import Contract, Outcome


class Decision(Contract):
    facts: WindowFacts
    expected: Outcome
    baseline: Outcome | None
    focused: Outcome | None
    guarded: Outcome | None
    reason: Reason


class Order(Contract):
    case_id: str
    question: str
    v7: Decision
    v8: Decision


class Scores(Contract):
    correct: int
    unsafe: int
    review: int


class ModelResult(Contract):
    model: Literal["0.5B", "1.5B"]
    audit: Audit
    v8_before: Scores
    v8_after: Scores
    orders: tuple[Order, ...]


class Report(Contract):
    dataset: Literal["returns-dev-01"] = "returns-dev-01"
    oracle: Literal["r1-draft"] = "r1-draft"
    release_evidence: Literal[False] = False
    models: tuple[ModelResult, ModelResult]


def _decision(batch: Batch, row: Replay, version: Literal["v7", "v8"]) -> Decision:
    key = (row.focused.case_id, version)
    old = version == "v7"
    return Decision(
        facts=batch.facts[key],
        expected=row.focused.expected_old if old else row.focused.expected_new,
        baseline=row.baseline.old if old else row.baseline.new,
        focused=row.focused.old if old else row.focused.new,
        guarded=batch.checks[key].outcome,
        reason=batch.checks[key].reason,
    )


def _scores(orders: tuple[Order, ...], stage: Literal["focused", "guarded"]) -> Scores:
    pairs = [(o.v8.expected, getattr(o.v8, stage)) for o in orders]
    return Scores(
        correct=sum(actual == expected for expected, actual in pairs),
        unsafe=sum(actual == "승인" and expected != "승인" for expected, actual in pairs),
        review=sum(actual == "검토" for _, actual in pairs),
    )


def report() -> Report:
    batches = replay(check_prediction)
    questions = {c["id"]: c["question"] for c in json.loads(store.data_file("cases"))}

    def summarize(model: Literal["0.5B", "1.5B"]) -> ModelResult:
        batch = batches[model]
        orders = tuple(
            Order(
                case_id=row.focused.case_id,
                question=questions[row.focused.case_id],
                v7=_decision(batch, row, "v7"),
                v8=_decision(batch, row, "v8"),
            )
            for row in batch.rows
        )
        return ModelResult(
            model=model,
            audit=audit_safeguards(batch.rows),
            v8_before=_scores(orders, "focused"),
            v8_after=_scores(orders, "guarded"),
            orders=orders,
        )

    return Report(models=(summarize("0.5B"), summarize("1.5B")))
