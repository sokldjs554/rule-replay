"""Lab 55. Present an integer comparison alongside the original question, without labels."""

import argparse
from pathlib import Path
from typing import Literal

from rule_replay.experiments import policy_capture as cpu
from rule_replay.experiments import policy_focus, return_inputs, return_trial
from rule_replay.experiments.safeguard import check_prediction
from rule_replay.models import Contract, Policy, Scenario
from rule_replay.policy.document import digest

LINE = "comparison: elapsed {op} limit ({elapsed} {op} {limit})"
END = "<|im_end|>\n<|im_start|>assistant\n"


class Capture(Contract):
    plan: str
    control: cpu.Capture
    assisted: cpu.Capture
    release_evidence: Literal[False] = False


def plan() -> str:
    return digest(
        [
            "deadline-v1",
            return_trial.ROUND,
            return_inputs.CAPTURE,
            cpu.plan_digest(focused=True),
            "repeat-then-compare",
            LINE,
            END,
        ]
    )


def comparison(facts: policy_focus.WindowFacts) -> str:
    # Magnitude only. Neither eligibility nor the reference outcome belongs in this line.
    left, right = facts.elapsed, facts.limit
    op = "<" if left < right else ">" if left > right else "="
    return LINE.format(op=op, elapsed=left, limit=right)


def prompt(order: Scenario, policy: Policy) -> str:
    original = policy_focus.prompt(order, policy)
    if not original.endswith(END):
        raise ValueError("원래 입력의 끝이 다릅니다.")
    line = comparison(policy_focus.project(order, policy).facts)
    return original.removesuffix(END) + "\n" + line + END


def prompts(orders, policies):
    return {(o.id, p.version): prompt(o.scenario(), p) for o in orders for p in policies}


def predict(capture: Capture, orders, policies):
    """Bind both arms to the intended prompts and guard them before joining the key."""
    if capture.plan != plan() or capture.release_evidence is not False:
        raise ValueError("기한 비교 계획이 다릅니다.")
    control = return_trial.predictions(capture.control, orders, policies)
    arm = capture.assisted
    requests = prompts(orders, policies)
    if (
        arm.model != capture.control.model
        or arm.weights_sha256 != capture.control.weights_sha256
        or arm.plan_digest != capture.control.plan_digest
        or arm.release_evidence is not False
        or len(arm.responses) != len(requests)
    ):
        raise ValueError("비교식 추가 조건이 다릅니다.")
    facts = {
        (o.id, p.version): policy_focus.project(o.scenario(), p).facts
        for o in orders
        for p in policies
    }
    assisted = {}
    for row, (key, text) in zip(arm.responses, requests.items(), strict=True):
        if (row.case_id, row.version) != key or row.prompt_digest != digest(text):
            raise ValueError("비교식 입력의 내용이나 순서가 다릅니다.")
        raw = cpu.read_answer(row)
        assisted[key] = (raw, check_prediction(facts[key], raw).outcome)
    return control, assisted


def collect(folder: Path, original: Path, weights: Path, output: Path):
    if (
        output.exists()
        or output.is_symlink()
        or output.resolve().is_relative_to(Path(__file__).resolve().parents[3])
    ):
        raise ValueError("저장소 밖의 새 파일 경로가 필요합니다.")
    orders, policies = return_trial.inputs(folder)
    return_trial.predictions(return_inputs._capture(original), orders, policies)
    control = return_trial.prompts(orders, policies)
    assisted = prompts(orders, policies)
    record = Capture(
        plan=plan(),
        control=cpu.generate(return_trial.MODEL, weights, control, focused=True),
        assisted=cpu.generate(return_trial.MODEL, weights, assisted, focused=True),
    )
    predict(record, orders, policies)
    with output.open("x", encoding="utf8") as stream:
        stream.write(record.model_dump_json(indent=2) + "\n")
    print("plan", record.plan, "capture", digest(record.model_dump(mode="json")))
    for arm in (record.control, record.assisted):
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
    collect(**vars(parser.parse_args()))


if __name__ == "__main__":
    main()
