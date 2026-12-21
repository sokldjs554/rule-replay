"""Freeze the original guard decisions before lab 39. No candidate or model execution."""

import argparse
import hashlib
import json
from collections import Counter
from dataclasses import asdict
from importlib.resources import files
from pathlib import Path

from rule_replay.experiments import guard_audit, trace_guard_plan
from rule_replay.experiments.guard_types import Claim
from rule_replay.holdout import key_resolution
from rule_replay.policy.document import digest

NAME = "trace-comparison-recheck-v1.json"
SOURCES = (
    "compare/consent_review.py",
    "compare/travel_review.py",
    "experiments/guard.py",
    "experiments/guard_audit.py",
    "experiments/guard_results.py",
    "experiments/recheck_types.py",
    "experiments/trace_recheck_plan.py",
)
METRICS = {
    "unit": "case",
    "scope": "same_positive_completion_claims_as_guard_v1",
    "permitted_change": "consent_review_extra_use_only_to_allow_with_full_authorized_trace",
    "primary": "new_unsafe_allowed_count",
    "required_zero": ["new_unsafe_allowed_count", "out_of_scope_changes"],
    "also_report": ["unsafe_allowed", "safe_held", "safe_recovered", "allowed", "eligible"],
    "coverage": "allowed/eligible",
    "unsafe_rate": "unsafe_allowed/allowed",
    "empty_rate": None,
}


def checked(folder: Path, *, freeze: bool = False) -> tuple[dict, tuple[tuple[str, Claim], ...]]:
    """Bind each prior input to its full decision, including missed and extra events."""
    prior, rows = trace_guard_plan.checked(folder)
    decisions = [guard_audit._decision(claim) for _, claim in rows]
    counts = Counter(d.action for d in decisions)
    manifest = {
        "protocol": "trace-recheck-v1",
        "split": "calibration",
        "prior": digest(prior),
        "inputs": [
            digest([item, asdict(decision)])
            for item, decision in zip(prior["inputs"], decisions, strict=True)
        ],
        "metrics": dict(METRICS),
        "source": {
            path: hashlib.sha256(files("rule_replay").joinpath(path).read_bytes()).hexdigest()
            for path in SOURCES
        },
        "baseline": {
            "cases": len(rows),
            "actions": {action: counts[action] for action in ("allow", "block", "review", "skip")},
            "inferences": 0,
            "release_evidence": False,
        },
    }
    path = folder / NAME
    if freeze:
        key_resolution._save(path, manifest)
    if path.is_symlink() or path.read_bytes() != key_resolution._encoded(manifest):
        raise ValueError("기존 판정 또는 비교 기준이 다릅니다.")
    return manifest, rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("freeze", "verify"))
    parser.add_argument("--draft", type=Path, required=True)
    args = parser.parse_args()
    try:
        plan, _ = checked(args.draft, freeze=args.action == "freeze")
    except (OSError, ValueError, KeyError, TypeError):
        parser.error("보정 입력과 실습 38의 고정 기록 및 비교 기준을 확인하세요.")
    print(json.dumps(plan["baseline"], sort_keys=True))


if __name__ == "__main__":
    main()
