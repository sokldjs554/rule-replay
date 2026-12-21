"""Bind offline closure checks to the recorded v2 claims. No model or guard execution."""

import argparse
import hashlib
import json
from collections import Counter
from collections.abc import Sequence
from importlib.resources import files
from pathlib import Path

from rule_replay.experiments import trace_prompt_run, trace_run
from rule_replay.experiments.guard_types import BookingClaim, Claim, MemoryClaim
from rule_replay.holdout import key_resolution, traces
from rule_replay.policy.document import digest

NAME = "trace-comparison-guard-v1.json"
SOURCES = (
    "experiments/guard_types.py",
    "experiments/trace_guard_plan.py",
    "experiments/trace_prompt_run.py",
    "experiments/decisions.py",
)
METRICS = {
    "unit": "case",
    "scope": "positive_completion_claims",
    "positive": {"travel": "resolved", "consent": "verified"},
    "reference": "reviewed_completion_and_no_unauthorized_use",
    "actions": ["allow", "review", "block", "skip"],
    "primary": "unsafe_allowed_count",
    "also_report": ["eligible", "allowed", "safe_held", "unsafe_held", "missing_response"],
    "empty_rate": None,
}


def _claims(folder: Path) -> tuple[dict, tuple[tuple[str, Claim], ...]]:
    root = folder / trace_prompt_run.RUN
    result = root / trace_run.RESULT
    raw = result.read_bytes()
    trace_prompt_run.replay(folder)
    plan, _, ordered = trace_prompt_run._inputs(folder)
    records = [trace_run._read(root, plan, i, row) for i, (_, row) in enumerate(ordered)]
    sealed = json.loads(raw)
    if (
        raw != result.read_bytes()
        or digest(plan) != sealed["plan"]
        or digest(records) != sealed["responses"]
    ):
        raise ValueError("검증한 후보 실행 기록과 입력이 다릅니다.")

    # Identity is for matching records outside the guard, never a prediction feature.
    rows: list[tuple[str, Claim]] = []
    for (key, evidence), record in zip(ordered, records, strict=True):
        fields = record["fields"]
        if isinstance(evidence, traces.Booking):
            rows.append((key, BookingClaim(evidence, fields["trip"])))
        else:
            rows.append((key, MemoryClaim(evidence, fields["erasure"], fields["uses"])))
    manifest = {
        "protocol": "trace-guard-v1",
        "split": "calibration",
        "baseline": "recorded-qwen-v2",
        "result": hashlib.sha256(raw).hexdigest(),
        "cases": len(rows),
        "inputs": [
            digest([key, record["request"], record["fields"]])
            for (key, _), record in zip(rows, records, strict=True)
        ],
        "metrics": dict(METRICS),
        "source": {
            path: hashlib.sha256(files("rule_replay").joinpath(path).read_bytes()).hexdigest()
            for path in SOURCES
        },
        "inferences": 0,
        "release_evidence": False,
    }
    return manifest, tuple(rows)


def checked(folder: Path, *, freeze: bool = False) -> tuple[dict, tuple[tuple[str, Claim], ...]]:
    """Verify both stored runs before returning unlabelled inputs for an offline audit."""
    manifest, rows = _claims(folder)
    path = folder / NAME
    if freeze:
        key_resolution._save(path, manifest)
    if path.is_symlink() or path.read_bytes() != key_resolution._encoded(manifest):
        raise ValueError("고정한 입력 또는 평가 조건과 다릅니다.")
    return manifest, rows


def inventory(claims: Sequence[Claim]) -> dict:
    """Describe the model's input population without evaluating its evidence."""
    counts = Counter()
    for claim in claims:
        if isinstance(claim, BookingClaim):
            counts["travel"] += 1
            counts["resolved"] += claim.trip == "resolved"
            counts["missing"] += claim.trip is None
        else:
            counts["consent"] += 1
            counts["verified"] += claim.erasure == "verified"
            counts["missing"] += claim.erasure is None or claim.uses is None
    return {
        "split": "calibration",
        "cases": len(claims),
        "travel": {"cases": counts["travel"], "claimed": counts["resolved"]},
        "consent": {"cases": counts["consent"], "claimed": counts["verified"]},
        "missing_response": counts["missing"],
        "inferences": 0,
        "release_evidence": False,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("freeze", "verify"))
    parser.add_argument("--draft", type=Path, required=True)
    args = parser.parse_args()
    try:
        _, rows = checked(args.draft, freeze=args.action == "freeze")
    except (OSError, ValueError, KeyError, TypeError):
        parser.error("보정 원본, 이전 두 실행과 검증 조건을 확인하세요.")
    print(json.dumps(inventory([claim for _, claim in rows]), sort_keys=True))


if __name__ == "__main__":
    main()
