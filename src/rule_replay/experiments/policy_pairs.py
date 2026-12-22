"""Join captured responses to public draft labels only after both models finish."""

import json
from dataclasses import dataclass
from typing import Literal

from rule_replay import store
from rule_replay.experiments.policy_capture import (
    MODELS,
    VERSIONS,
    Capture,
    plan_digest,
    read_answer,
    requests,
)
from rule_replay.models import Oracle, Outcome, Policy, Scenario
from rule_replay.policy.document import digest, parse

ORACLE_DIGEST = "0bdfd939c922585d7bb79a6db96bc2cbff37befd0fb9f12089361a9771695837"
Scope = Literal["stable", "change", "review"]
Kind = Literal[
    "exact", "incomplete", "recovered", "both_wrong", "regression", "missed", "misdirected"
]


@dataclass(frozen=True)
class PolicyPair:
    case_id: str
    expected_old: Outcome
    expected_new: Outcome
    old: Outcome | None
    new: Outcome | None


@dataclass(frozen=True)
class Shift:
    scope: Scope
    kind: Kind
    unsafe: bool | None


@dataclass(frozen=True)
class Comparison:
    comparable: int
    improved: tuple[str, ...]
    regressed: tuple[str, ...]
    incomplete: tuple[str, ...]
    delta: float | None
    new_unsafe: tuple[str, ...]
    cleared_unsafe: tuple[str, ...]
    unknown_safety: tuple[str, ...]


def checked_labels():
    raw = json.loads(store.data_file("oracle"))
    if digest(raw) != ORACLE_DIGEST:
        raise ValueError("고정한 개발 정답표와 다릅니다.")
    oracle = Oracle.model_validate(raw)
    before, after = [parse(Policy.model_validate_json(store.data_file(v))) for v in VERSIONS]
    cases = [Scenario.model_validate(c) for c in json.loads(store.data_file("cases"))]
    store.validate(before, after, cases, oracle)
    return oracle.labels


def validated_answers(
    capture: Capture, model: str, *, focused: bool = False
) -> dict[tuple[str, str], Outcome | None]:
    """Verify prompt bindings without loading labels."""
    if (
        model not in MODELS
        or capture.model != model
        or capture.weights_sha256 != MODELS[model]["sha256"]
        or capture.plan_digest != plan_digest(focused=focused)
        or capture.release_evidence is not False
    ):
        raise ValueError("모델 또는 실행 조건이 다릅니다.")
    prompts = requests(focused=focused)
    answers = {}
    for row in capture.responses:
        key = (row.case_id, row.version)
        if key in answers or key not in prompts or row.prompt_digest != digest(prompts[key]):
            raise ValueError("중복, 범위 밖 응답 또는 프롬프트 불일치")
        answers[key] = read_answer(row)
    if answers.keys() != prompts.keys():
        raise ValueError("필수 응답 기록이 없습니다.")
    return answers


def pairs(capture: Capture, model: str, *, focused: bool = False) -> tuple[PolicyPair, ...]:
    answers = validated_answers(capture, model, focused=focused)
    return tuple(
        PolicyPair(
            label.case_id,
            label.old,
            label.new,
            answers[label.case_id, "v7"],
            answers[label.case_id, "v8"],
        )
        for label in checked_labels()
    )


def recorded() -> tuple[tuple[PolicyPair, ...], tuple[PolicyPair, ...]]:
    baseline = Capture.model_validate_json(store.data_file("policy_qwen_05"))
    candidate = Capture.model_validate_json(store.data_file("policy_qwen_15"))
    fingerprints = (
        "e69789354f96be4cf5c0b367de988d74d5df3d135c7557f6a22a26b02c6c1fa8",
        "c86a0977346f93b869bb38f499980993cb225c77951f93a5a0f3f2871158823a",
    )
    for capture, expected in zip((baseline, candidate), fingerprints, strict=True):
        if digest(capture.model_dump(mode="json")) != expected:
            raise ValueError("공개한 모델 응답 기록이 변경됐습니다.")
    return pairs(baseline, "0.5B"), pairs(candidate, "1.5B")
