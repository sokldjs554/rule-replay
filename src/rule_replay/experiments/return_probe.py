"""Lab 54. Repeat the original prompt and omit only the customer question, without labels."""

import argparse
from pathlib import Path
from typing import Literal

from rule_replay.experiments import policy_capture as cpu
from rule_replay.experiments import policy_focus, return_inputs, return_trial
from rule_replay.experiments.safeguard import check_prediction
from rule_replay.models import Contract, Policy, Scenario
from rule_replay.policy.document import digest


class Probe(Contract):
    plan: str
    control: cpu.Capture
    omitted: cpu.Capture
    release_evidence: Literal[False] = False


def plan() -> str:
    return digest(
        [
            "question-omission-v1",
            return_trial.ROUND,
            return_inputs.CAPTURE,
            cpu.plan_digest(focused=True),
            "repeat",
            "drop-question-line",
            "all-orders-both-versions",
        ]
    )


def omit_question(order: Scenario, policy: Policy) -> str:
    original = policy_focus.prompt(order, policy)
    prefix = f"<|im_start|>system\n{policy_focus.SYSTEM}<|im_end|>\n<|im_start|>user\n"
    line = order.question + "\n"
    if not order.question.strip() or not original.startswith(prefix + line):
        raise ValueError("질문 위치가 다릅니다.")
    return prefix + original[len(prefix + line) :]


def prompts(orders, policies):
    return {(o.id, p.version): omit_question(o.scenario(), p) for o in orders for p in policies}


def predict(probe: Probe, orders, policies):
    """Bind both arms to their own ordered requests before opening the key."""
    if probe.plan != plan() or probe.release_evidence is not False:
        raise ValueError("질문 제거 실험 계획이 변경됐습니다.")
    control = return_trial.predictions(probe.control, orders, policies)
    arm = probe.omitted
    expected = prompts(orders, policies)
    if (
        arm.model != probe.control.model
        or arm.weights_sha256 != probe.control.weights_sha256
        or arm.plan_digest != probe.control.plan_digest
        or arm.release_evidence is not False
        or len(arm.responses) != len(expected)
    ):
        raise ValueError("비교 조건이 다릅니다.")
    facts = {
        (o.id, p.version): policy_focus.project(o.scenario(), p).facts
        for o in orders
        for p in policies
    }
    omitted = {}
    for response, (key, prompt) in zip(arm.responses, expected.items(), strict=True):
        if (response.case_id, response.version) != key or response.prompt_digest != digest(prompt):
            raise ValueError("질문 제거 입력의 순서나 내용이 다릅니다.")
        raw = cpu.read_answer(response)
        omitted[key] = (raw, check_prediction(facts[key], raw).outcome)
    return control, omitted


def collect(folder: Path, original: Path, weights: Path, output: Path):
    if (
        output.exists()
        or output.is_symlink()
        or output.resolve().is_relative_to(Path(__file__).resolve().parents[3])
    ):
        raise ValueError("저장소 밖의 새 파일 경로가 필요합니다.")
    orders, policies = return_trial.inputs(folder)
    return_trial.predictions(return_inputs._capture(original), orders, policies)
    arms = (return_trial.prompts(orders, policies), prompts(orders, policies))
    results = []
    for requests in arms:
        results.append(cpu.generate(return_trial.MODEL, weights, requests, focused=True))
    probe = Probe(plan=plan(), control=results[0], omitted=results[1])
    predict(probe, orders, policies)
    with output.open("x", encoding="utf8") as stream:
        stream.write(probe.model_dump_json(indent=2) + "\n")
    print("plan", probe.plan, "capture", digest(probe.model_dump(mode="json")))
    for arm in results:
        print(
            "responses",
            len(arm.responses),
            "readable",
            sum(cpu.read_answer(r) is not None for r in arm.responses),
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("folder", "original", "weights", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    collect(**vars(args))


if __name__ == "__main__":
    main()
