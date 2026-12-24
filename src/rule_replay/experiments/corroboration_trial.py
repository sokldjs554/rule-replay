"""Prepare label-free lab 59 inputs and run a supplied rule before loading the key."""

import argparse
from collections import Counter
from collections.abc import Callable
from pathlib import Path
from typing import get_args

from rule_replay import store
from rule_replay.experiments import independent_retry, retry_inputs, retry_policy
from rule_replay.experiments.corroboration_inputs import (
    Proposal,
    Reason,
    Source,
    Trace,
    validate_source,
    validate_trace,
)
from rule_replay.experiments.residual import audit_candidate
from rule_replay.experiments.residual_inputs import Summary, Trial
from rule_replay.holdout.return_pool import Order
from rule_replay.models import Outcome, Policy
from rule_replay.policy.document import digest, parse

Pair = tuple[Trace, Source]
Rule = Callable[[Trace, Source | None], Proposal]


def pair(order: Order, policy: Policy, request: retry_inputs.Request) -> Pair:
    if (request.order_id, request.version) != (order.id, policy.version):
        raise ValueError("주문 또는 정책 판본이 다릅니다.")
    doc = parse(policy)
    matches = [clause for clause in doc.clauses if clause.subject == order.product]
    if doc.problems or len(matches) != 1:
        raise ValueError("주문에 적용할 조항을 특정할 수 없습니다.")
    clause = matches[0]
    binding = digest(["corroboration-59", order.id, order.product, doc.digest, clause.key])
    source = Source(
        binding,
        order.purchase,
        order.receipt,
        order.requested,
        policy.effective_from,
        policy.transition,
        clause.anchor,
        clause.unit,
        clause.limit,
        clause.inclusive,
    )
    validate_source(source)
    called, reply, shadow = retry_inputs._run_one(request, retry_policy.reconsider)
    if not called and request.assisted is not None:
        raise ValueError("호출하지 않은 응답이 있습니다.")
    trace = Trace(binding, request.facts, request.original, called, reply, shadow)
    validate_trace(trace)
    return trace, source


def prepare(folder: Path, candidates: Path, run: Path) -> dict[retry_inputs.Key, Pair]:
    batch, requests = independent_retry.verified_requests(folder, candidates, run)
    policies = tuple(Policy.model_validate_json(store.data_file(v)) for v in ("v7", "v8"))
    keys = ((o, p) for o in batch.orders for p in policies)
    pairs = {(o.id, p.version): pair(o, p, r) for (o, p), r in zip(keys, requests, strict=True)}
    if len(pairs) != 96 or len({t.binding for t, _ in pairs.values()}) != len(pairs):
        raise ValueError("주문과 판본별 입력을 확인하세요.")
    return pairs


def scored_trials(folder: Path, candidates: Path, run: Path, rule: Rule) -> tuple[Trial, ...]:
    """Finish all proposals first. The verified key is used for auditing only."""
    inputs = prepare(folder, candidates, run)
    outputs = {}
    for key, (trace, source) in inputs.items():
        decision = rule(trace, source)
        if (
            not isinstance(decision, Proposal)
            or decision.reason not in get_args(Reason)
            or decision.outcome not in (*get_args(Outcome), None)
        ):
            raise ValueError("수정 후보 형식이 다릅니다.")
        outputs[key] = decision.outcome
    rows = independent_retry.verified_rows(folder, candidates, run)
    trials = []
    if len(rows) != len(inputs) or {(r.order_id, r.version) for r in rows} != inputs.keys():
        raise ValueError("정답표와 후보의 주문 및 판본 범위가 다릅니다.")
    for row in rows:
        key = row.order_id, row.version
        trace, _ = inputs[key]
        candidate = outputs[key]
        if (trace.facts, trace.original, trace.called, trace.reply, trace.shadow) != (
            row.facts,
            row.original,
            row.called,
            row.reply,
            row.shadow,
        ):
            raise ValueError("실행 기록이 달라졌습니다.")
        trials.append(Trial(row, candidate))
    return tuple(trials)


def evaluate(folder: Path, candidates: Path, run: Path, rule: Rule) -> Summary:
    return audit_candidate(scored_trials(folder, candidates, run, rule))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("folder", "candidates", "run"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    try:
        inputs = prepare(**vars(args)).values()
    except (OSError, ValueError, RecursionError, KeyError, TypeError, StopIteration):
        parser.exit(2, "원본 및 고정 실행 기록을 확인하세요.\n")
    print("decisions", len(inputs), "retries", sum(t.called for t, _ in inputs))
    print("source units", dict(Counter(s.unit for _, s in inputs)))


if __name__ == "__main__":
    main()
