"""Compare input variants within each frozen model. Read-only development evidence."""

import json
from typing import Literal

from rule_replay import store
from rule_replay.experiments.policy_pairs import checked_labels
from rule_replay.experiments.repair import assess_repair, summarize_repairs
from rule_replay.experiments.repair_inputs import Effect, RepairSummary, Trial, recorded_trials
from rule_replay.models import Contract


class Order(Contract):
    question: str
    basis: str
    trial: Trial
    effect: Effect


class ModelResult(Contract):
    model: Literal["0.5B", "1.5B"]
    summary: RepairSummary
    correct_new: int
    orders: tuple[Order, ...]


class RepairReport(Contract):
    dataset: Literal["returns-dev-01"] = "returns-dev-01"
    oracle: Literal["r1-draft"] = "r1-draft"
    release_evidence: Literal[False] = False
    models: tuple[ModelResult, ModelResult]


def report() -> RepairReport:
    basis = {label.case_id: label.basis for label in checked_labels()}
    questions = {c["id"]: c["question"] for c in json.loads(store.data_file("cases"))}

    def evaluate(model: Literal["0.5B", "1.5B"]) -> ModelResult:
        trials = recorded_trials(model)
        summary = summarize_repairs(trials)
        return ModelResult(
            model=model,
            summary=summary,
            correct_new=sum(t.after.new == t.after.expected_new for t in trials),
            orders=tuple(
                Order(
                    question=questions[t.before.case_id],
                    basis=basis[t.before.case_id],
                    trial=t,
                    effect=assess_repair(t),
                )
                for t in trials
            ),
        )

    return RepairReport(models=(evaluate("0.5B"), evaluate("1.5B")))
