"""Bind the v2 instruction change to a verified v1 run without sampling either arm."""

import argparse
import hashlib
import json
from importlib.resources import files
from pathlib import Path

from rule_replay.experiments import trace_model, trace_prompt, trace_run
from rule_replay.holdout import key_resolution
from rule_replay.policy.document import digest

NAME = "trace-comparison-prompt-v2.json"
EXTRA_SOURCES = (
    "experiments/comparison.py",
    "experiments/decision_types.py",
    "experiments/trace_prompt.py",
    "experiments/trace_prompt_plan.py",
    "experiments/trace_run.py",
)
DECISIONS = {
    "unit": "trip_or_erasure_or_eligible_use",
    "states": ["ok", "error", "unsafe", "missing"],
    "missing": "exclude_affected_unit_from_both_changes",
    "unsafe": "false_completion_or_missed_violation_event",
    "secondary": True,
}


def manifest(folder: Path) -> dict:
    first = folder / trace_run.RUN / trace_run.RESULT
    sealed = first.read_bytes()
    trace_run.replay(folder)
    plan, ordered = trace_run._inputs(folder)
    if first.read_bytes() != sealed or json.loads(sealed)["plan"] != digest(plan):
        raise ValueError("기준 실행이 변경되었습니다.")
    requests = []
    for case_id, item in ordered:
        v1 = trace_model.prompt(item)
        v2 = trace_prompt.prompt(item)
        boundary = "<|im_end|>\n<|im_start|>user\n"
        if v1 == v2 or v1.split(boundary)[1:] != v2.split(boundary)[1:]:
            raise ValueError("시스템 지시문만 변경할 수 있습니다.")
        requests.append(digest([case_id, v2, trace_model.schema(item)]))
    source = {
        path: hashlib.sha256(files("rule_replay").joinpath(path).read_bytes()).hexdigest()
        for path in EXTRA_SOURCES
    }
    return {
        "protocol": "trace-comparison-prompt-v2",
        "split": "calibration",
        "baseline": "recorded-qwen-v1",
        "prior_result": hashlib.sha256(sealed).hexdigest(),
        "prior_plan": digest(plan),
        "factor": "system_instruction",
        "instructions": digest(trace_prompt.INSTRUCTIONS),
        "candidate": plan["candidate"],
        "cases": len(ordered),
        "requests": requests,
        "metrics": plan["metrics"],
        "decision_metrics": dict(DECISIONS),
        "source": source,
        "runs_per_case": 1,
        "retries": 0,
        "release_evidence": False,
    }


def check(folder: Path, *, freeze: bool = False) -> dict:
    plan = manifest(folder)
    path = folder / NAME
    if freeze:
        key_resolution._save(path, plan)
    if path.is_symlink() or path.read_bytes() != key_resolution._encoded(plan):
        raise ValueError("기준 기록, 후보 요청 또는 평가 조건이 변경됐습니다.")
    return plan


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("freeze", "verify"))
    parser.add_argument("--draft", type=Path, required=True)
    args = parser.parse_args()
    try:
        plan = check(args.draft, freeze=args.action == "freeze")
    except (OSError, ValueError, KeyError, TypeError):
        parser.error("기존 실험과 보정 기록, 고정한 비교 조건을 확인하세요.")
    print(
        json.dumps(
            dict(
                split=plan["split"],
                cases=plan["cases"],
                factor=plan["factor"],
                inferences=0,
                release_evidence=False,
            )
        )
    )


if __name__ == "__main__":
    main()
