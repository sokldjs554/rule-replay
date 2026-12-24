"""Use the same ordered, verified model records on both arms before loading the key."""

from collections.abc import Callable

from rule_replay import store
from rule_replay.experiments import corroboration, corroboration_trial, retry_inputs, retry_policy
from rule_replay.experiments.policy_focus import project
from rule_replay.experiments.residual_inputs import Trial, validate_trials
from rule_replay.holdout import retest_protocol, return_key
from rule_replay.models import Outcome, Policy


def compare(
    batch: return_key.Batch,
    requests: tuple[retry_inputs.Request, ...],
    load_key: Callable[[], dict[retry_inputs.Key, Outcome]],
) -> tuple[Trial, ...]:
    """Pass the frozen batch and verified capture here. No inference or file writes."""
    retest_protocol.verify_protocol()
    if batch.protocol != return_key.RETEST_PROTOCOL:
        raise ValueError("실습 60 검토 자료가 필요합니다.")
    policies = tuple(Policy.model_validate_json(store.data_file(v)) for v in ("v7", "v8"))
    inputs = ((o, p) for o in batch.orders for p in policies)
    proposals = []
    for (order, policy), request in zip(inputs, requests, strict=True):
        trace, source = corroboration_trial.pair(order, policy, request)
        if trace.facts != project(order.scenario(), policy).facts:
            raise ValueError("기록의 수치와 모델 입력이 다릅니다.")
        proposals.append(corroboration.propose(trace, source).outcome)
    replay = retry_inputs.replay(requests, retry_policy.reconsider, load_key)
    rows = tuple(Trial(row, value) for row, value in zip(replay.rows, proposals, strict=True))
    validate_trials(rows)
    return rows
