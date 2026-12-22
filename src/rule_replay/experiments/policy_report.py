"""Read-only, public development evidence for the API and the static showcase."""

import json
from typing import Literal

from rule_replay import store
from rule_replay.experiments.policy_pairs import (
    Comparison,
    PolicyPair,
    Shift,
    checked_labels,
    recorded,
)
from rule_replay.experiments.shifts import classify_shift, compare_models
from rule_replay.models import Contract, Outcome


class Prediction(Contract):
    old: Outcome | None
    new: Outcome | None
    shift: Shift


class Order(Contract):
    case_id: str
    question: str
    basis: str
    expected_old: Outcome
    expected_new: Outcome
    baseline: Prediction
    candidate: Prediction


class Scores(Contract):
    model: str
    correct_old: int
    correct_new: int
    approvals_new: int
    exact: int
    unsafe: int
    missing_new: int


class PolicyReport(Contract):
    dataset: Literal["returns-dev-01"] = "returns-dev-01"
    oracle: Literal["r1-draft"] = "r1-draft"
    release_evidence: Literal[False] = False
    baseline: Scores
    candidate: Scores
    comparison: Comparison
    orders: tuple[Order, ...]


def _prediction(row: PolicyPair) -> Prediction:
    return Prediction(old=row.old, new=row.new, shift=classify_shift(row))


def _scores(name: str, rows: tuple[PolicyPair, ...]) -> Scores:
    shifts = [classify_shift(row) for row in rows]
    return Scores(
        model=name,
        correct_old=sum(row.old == row.expected_old for row in rows),
        correct_new=sum(row.new == row.expected_new for row in rows),
        approvals_new=sum(row.new == "승인" for row in rows),
        exact=sum(s.kind == "exact" for s in shifts),
        unsafe=sum(s.unsafe is True for s in shifts),
        missing_new=sum(s.unsafe is None for s in shifts),
    )


def report() -> PolicyReport:
    baseline, candidate = recorded()
    comparison = compare_models(baseline, candidate)
    by_id = {r.case_id: r for r in candidate}
    basis = {r.case_id: r.basis for r in checked_labels()}
    questions = {c["id"]: c["question"] for c in json.loads(store.data_file("cases"))}
    return PolicyReport(
        baseline=_scores("0.5B", baseline),
        candidate=_scores("1.5B", candidate),
        comparison=comparison,
        orders=tuple(
            Order(
                case_id=row.case_id,
                question=questions[row.case_id],
                basis=basis[row.case_id],
                expected_old=row.expected_old,
                expected_new=row.expected_new,
                baseline=_prediction(row),
                candidate=_prediction(by_id[row.case_id]),
            )
            for row in baseline
        ),
    )
