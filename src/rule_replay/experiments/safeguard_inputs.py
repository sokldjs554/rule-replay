"""Lab 50. Check both sets of model answers before joining any development labels."""

import json
from collections.abc import Callable
from dataclasses import dataclass, replace
from typing import Literal, get_args

from rule_replay import store
from rule_replay.experiments.policy_capture import MODELS, VERSIONS
from rule_replay.experiments.policy_focus import WindowFacts, project
from rule_replay.experiments.policy_pairs import PolicyPair, validated_answers
from rule_replay.experiments.repair_inputs import Action, focused_capture, recorded_trials
from rule_replay.models import Outcome, Policy, Scenario
from rule_replay.policy.document import digest

Reason = Literal["missing", "uncertain", "past_limit", "inside_denial", "unchanged"]


@dataclass(frozen=True)
class Check:
    outcome: Outcome | None
    reason: Reason


@dataclass(frozen=True)
class Replay:
    baseline: PolicyPair
    focused: PolicyPair
    guarded: PolicyPair


@dataclass(frozen=True)
class Audit:
    recovered: tuple[str, ...]
    retained: tuple[str, ...]
    retention_rate: float | None
    fixed: tuple[str, ...]
    regressed: tuple[str, ...]
    unsafe: tuple[str, ...]
    promoted: tuple[str, ...]
    unresolved: tuple[str, ...]
    incomplete: tuple[str, ...]
    action: Action


@dataclass(frozen=True)
class Batch:
    rows: tuple[Replay, ...]
    checks: dict[tuple[str, str], Check]
    facts: dict[tuple[str, str], WindowFacts]


@dataclass(frozen=True)
class Observation:
    case_id: str
    version: str
    facts: WindowFacts
    prediction: Outcome | None


# Pin the same public development inputs independently of the oracle.
DATASET = "749f177403eca985f3cab5c598d981c73b7dfe7e772d6d8366f016c8a5748ba9"
POLICIES = {
    "v7": "7a636ed49950f5f6dd164ecb4a7b416936bed298846613dbcc576480c98efad4",
    "v8": "57540a6f438f99e21f411aa79166940ca29b715c3b4914e2b66f82a37a2a576b",
}


def prepare() -> dict[str, tuple[Observation, ...]]:
    """Keep answers, normalized policy evidence and routing IDs separate from the key."""
    orders = [Scenario.model_validate(c) for c in json.loads(store.data_file("cases"))]
    policies = [Policy.model_validate_json(store.data_file(v)) for v in VERSIONS]
    if store.fingerprint(orders) != DATASET or any(
        digest(policy.model_dump(mode="json")) != POLICIES[version]
        for version, policy in zip(VERSIONS, policies, strict=True)
    ):
        raise ValueError("고정한 공개 주문 또는 정책과 다릅니다.")
    evidence = {
        (order.id, policy.version): project(order, policy).facts
        for order in orders
        if order.intent == "return"
        for policy in policies
    }
    batches = {}
    for model in MODELS:
        answers = validated_answers(focused_capture(model), model, focused=True)
        if answers.keys() != evidence.keys():
            raise ValueError("정책 근거와 응답 범위가 다릅니다.")
        batches[model] = tuple(
            Observation(case, version, facts, answers[case, version])
            for (case, version), facts in evidence.items()
        )
    return batches


def replay(
    check: Callable[[WindowFacts, Outcome | None], Check],
) -> dict[str, Batch]:
    """Freeze all checks before opening the answer key. The callback gets only two values."""
    decisions = {}
    prepared = prepare()
    for model, observations in prepared.items():
        for row in observations:
            result = check(row.facts, row.prediction)
            if (
                not isinstance(result, Check)
                or result.reason not in get_args(Reason)
                or result.outcome not in (*get_args(Outcome), None)
            ):
                raise ValueError("판정 함수의 반환 형식을 확인하세요.")
            decisions[model, row.case_id, row.version] = (row.prediction, result)

    results = {}
    for model in MODELS:
        rows = []
        checks = {}
        for trial in recorded_trials(model):
            focused = trial.after
            old, new = (decisions[model, focused.case_id, version] for version in VERSIONS)
            if (old[0], new[0]) != (focused.old, focused.new):
                raise ValueError("판정 후 입력 응답이 변경됐습니다.")
            checks[focused.case_id, "v7"] = old[1]
            checks[focused.case_id, "v8"] = new[1]
            guarded = replace(focused, old=old[1].outcome, new=new[1].outcome)
            rows.append(Replay(trial.before, focused, guarded))
        evidence = {(row.case_id, row.version): row.facts for row in prepared[model]}
        results[model] = Batch(tuple(rows), checks, evidence)
    return results
