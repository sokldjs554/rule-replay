"""Capture a complete, fixed question set without selecting on success or failure."""

import argparse
import json
from pathlib import Path
from typing import Literal

from rule_replay.experiments import boundary_plan, deadline_trial, policy_focus
from rule_replay.experiments import policy_capture as cpu
from rule_replay.experiments.safeguard import check_prediction
from rule_replay.holdout.retry_protocol import MODEL
from rule_replay.models import Contract
from rule_replay.policy.document import digest


class Capture(Contract):
    plan: str
    original: cpu.Capture
    retry: cpu.Capture | None
    release_evidence: Literal[False] = False


def prompts():
    policy = boundary_plan.policy()
    return {
        (o.id, policy.version): policy_focus.prompt(o.scenario(), policy)
        for o in boundary_plan.orders()
    }


def answers(part: cpu.Capture, expected: dict, *, model: str = MODEL):
    if (
        part.model != model
        or part.plan_digest != cpu.plan_digest(focused=True)
        or part.weights_sha256 != cpu.MODELS[model]["sha256"]
        or part.release_evidence is not False
    ):
        raise ValueError("고정 모델 또는 실행 조건이 다릅니다.")
    result = {}
    for (key, prompt), row in zip(expected.items(), part.responses, strict=True):
        if (row.case_id, row.version) != key or row.prompt_digest != digest(prompt):
            raise ValueError("모델 입력 또는 순서가 다릅니다.")
        result[key] = cpu.read_answer(row)
    return result


def retries(raw):
    policy = boundary_plan.policy()
    result = {}
    for order in boundary_plan.orders():
        key = order.id, policy.version
        scenario = order.scenario()
        facts = policy_focus.project(scenario, policy).facts
        if check_prediction(facts, raw[key]).reason == "inside_denial":
            result[key] = deadline_trial.prompt(scenario, policy)
    return result


def validate(data: Capture):
    return validate_run(data, model=MODEL, plan=boundary_plan.verify()["plan"])


def validate_run(data: Capture, *, model: str, plan: str):
    if data.plan != plan or data.release_evidence is not False:
        raise ValueError("실행 회차가 다릅니다.")
    raw = answers(data.original, prompts(), model=model)
    extra = retries(raw)
    if bool(extra) != (data.retry is not None):
        raise ValueError("재질의가 누락되거나 추가됐습니다.")
    return raw, answers(data.retry, extra, model=model) if data.retry is not None else {}


def generate(weights: Path) -> Capture:
    return generate_run(weights, model=MODEL, plan=boundary_plan.verify()["plan"])


def generate_run(weights: Path, *, model: str, plan: str) -> Capture:
    first = prompts()
    original = cpu.generate(model, weights, first, focused=True)
    extra = retries(answers(original, first, model=model))
    retry = cpu.generate(model, weights, extra, focused=True) if extra else None
    capture = Capture(plan=plan, original=original, retry=retry)
    validate_run(capture, model=model, plan=plan)
    return capture


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("weights", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.output.exists() or args.output.is_symlink():
        parser.exit(2, "새 출력 경로를 사용하세요.\n")
    capture = generate(args.weights)
    raw, extra = validate(capture)
    with args.output.open("x", encoding="utf8") as f:
        f.write(json.dumps(capture.model_dump(mode="json"), ensure_ascii=False, indent=2) + "\n")
    print(
        "original",
        len(raw),
        "retry",
        len(extra),
        "capture",
        digest(capture.model_dump(mode="json")),
    )


if __name__ == "__main__":
    main()
