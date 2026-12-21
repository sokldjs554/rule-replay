"""Freeze an offline calibration design without loading weights or running the candidate."""

import argparse
import hashlib
import json
from importlib.resources import files
from pathlib import Path

from rule_replay.experiments import trace_model
from rule_replay.holdout import key_resolution, trace_calibration
from rule_replay.policy.document import digest

NAME = "trace-comparison-v1.json"
# Pin the current baseline, renderer, validation, score and case-pair contracts.
SOURCES = (
    "compare/state.py",
    "compare/travel_review.py",
    "compare/consent_review.py",
    "data/travel_goal.json",
    "experiments/paired.py",
    "experiments/trace_model.py",
    "experiments/trace_plan.py",
    "experiments/trace_comparison.py",
    "holdout/trace_calibration.py",
    "holdout/trace_scoring.py",
    "holdout/scoring.py",
    "holdout/answer_key.py",
)
METRICS = {
    "unit": "case",
    "primary": "all_fields_match",
    "delta": "candidate_minus_baseline",
    "test": "exact_two_sided_mcnemar",
    "unavailable": "fail_keep_denominator",
    "risk_change": "both_fully_observed_only",
    "invalid_response": "whole_case_unavailable",
}


def manifest(folder: Path) -> dict:
    key, items, _ = trace_calibration.verified_inputs(folder)
    requests = [
        digest([case_id, trace_model.prompt(item), trace_model.schema(item)])
        for case_id, item in sorted(items.items())
    ]
    source = {
        path: hashlib.sha256(files("rule_replay").joinpath(path).read_bytes()).hexdigest()
        for path in SOURCES
    }
    return {
        "protocol": "trace-comparison-v1",
        "split": "calibration",
        "baseline": "rules-v1",
        "candidate": {
            "model": trace_model.MODEL,
            "revision": trace_model.REVISION,
            "file": trace_model.FILE,
            "sha256": trace_model.SHA256,
            "runtime": f"llama-cpp-python=={trace_model.RUNTIME}",
            "engine": dict(trace_model.ENGINE),
            "generation": dict(trace_model.DECODE),
        },
        "cases": len(items),
        "requests": requests,
        "key_digest": key,
        "source": source,
        "metrics": dict(METRICS),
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
        raise ValueError("실험 조건 또는 평가 자료가 변경됐습니다.")
    return plan


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("freeze", "verify"))
    parser.add_argument("--draft", type=Path, required=True)
    args = parser.parse_args()
    try:
        plan = check(args.draft, freeze=args.action == "freeze")
    except (OSError, ValueError, KeyError):
        parser.error("정답표, 분할, 검토 기록과 고정한 실험 조건을 확인하세요.")
    print(
        json.dumps(
            dict(
                split=plan["split"],
                cases=plan["cases"],
                baseline=plan["baseline"],
                candidate=plan["candidate"]["model"],
                inferences=0,
                release_evidence=False,
            )
        )
    )


if __name__ == "__main__":
    main()
