"""Single-attempt calibration capture and deterministic offline re-scoring."""

import argparse
import hashlib
import json
import sys
from collections import Counter
from dataclasses import asdict, replace
from pathlib import Path

from rule_replay.experiments import comparison, trace_model, trace_plan
from rule_replay.holdout import key_resolution, trace_calibration
from rule_replay.holdout.trace_scoring import Trial, validate
from rule_replay.policy.document import digest

RUN = "trace-comparison-run-v1"
RESULT = "summary.json"


def _inputs(folder: Path):
    plan = trace_plan.check(folder)
    key, items, _ = trace_calibration.verified_inputs(folder)
    ordered = sorted(items.items())
    requests = [
        digest([case_id, trace_model.prompt(item), trace_model.schema(item)])
        for case_id, item in ordered
    ]
    if key != plan["key_digest"] or requests != plan["requests"]:
        raise ValueError("실행 입력이 고정한 조건과 다릅니다.")
    return plan, ordered


def capture(folder: Path, weights: Path) -> None:
    """Claim the whole run exclusively. A crash must never trigger a second prediction."""
    plan, ordered = _inputs(folder)
    target = folder / RUN
    if target.exists() or target.is_symlink():
        raise FileExistsError("기존 실행을 보존합니다.")
    engine = trace_model.load(weights)
    target.mkdir(mode=0o700)
    for i, (_, item) in enumerate(ordered):
        response = trace_model.predict(engine, item)
        key_resolution._save(
            target / f"{i:03}.json",
            {"plan": digest(plan), "request": plan["requests"][i], **asdict(response)},
        )
        print(f"{i + 1}/{len(ordered)}", file=sys.stderr, flush=True)


def _read(target: Path, plan: dict, i: int, item) -> dict:
    path = target / f"{i:03}.json"
    raw = path.read_bytes()
    data = json.loads(raw)
    if (
        path.is_symlink()
        or not isinstance(data, dict)
        or raw != key_resolution._encoded(data)
        or set(data) != {"plan", "request", "status", "fields"}
        or data["plan"] != digest(plan)
        or data["request"] != plan["requests"][i]
    ):
        raise ValueError("기록의 회차 또는 요청이 다릅니다.")
    values = data["fields"]
    empty = trace_model.unavailable(item, "error").fields
    if not isinstance(values, dict) or set(values) != set(empty):
        raise ValueError("응답 필드가 다릅니다.")
    if data["status"] == "ok":
        if any(v is None for v in values.values()):
            raise ValueError("성공 응답이 불완전합니다.")
        if "uses" in values:
            if not isinstance(values["uses"], list):
                raise ValueError("위반 번호가 잘못되었습니다.")
            values["uses"] = tuple(values["uses"])
    elif data["status"] not in ("error", "invalid", "truncated") or values != empty:
        raise ValueError("응답 상태와 판정이 다릅니다.")
    return data


def _totals(rows: tuple[Trial, ...]) -> dict:
    totals = trace_calibration.report(rows)
    totals.pop("baseline")
    return totals


def _report(left: tuple[Trial, ...], right: tuple[Trial, ...]) -> dict:
    return {
        "rules": _totals(left),
        "candidate": _totals(right),
        "comparison": asdict(comparison.compare_runs(left, right)),
    }


def replay(folder: Path, *, seal: bool = False) -> dict:
    """Recheck every receipt, recompute the baseline and verify the aggregate."""
    plan, ordered = _inputs(folder)
    target = folder / RUN
    expected_files = {f"{i:03}.json" for i in range(len(ordered))}
    if target.is_symlink() or {p.name for p in target.iterdir()} - {RESULT} != expected_files:
        raise ValueError("실행 기록이 누락되거나 추가되었습니다.")
    records = {k: _read(target, plan, i, item) for i, (k, item) in enumerate(ordered)}
    left = trace_calibration.prepare(folder)
    if {r.case_id for r in left} != set(records) or trace_plan.check(folder) != plan:
        raise ValueError("채점 중 입력이 바뀌었습니다.")
    right = tuple(replace(r, actual=records[r.case_id]["fields"][r.field]) for r in left)
    validate(right)
    by_domain = {}
    for name, travel in (("travel", True), ("consent", False)):
        by_domain[name] = _report(
            tuple(r for r in left if (r.field == "trip") == travel),
            tuple(r for r in right if (r.field == "trip") == travel),
        )
    report = {
        "scope": "calibration",
        "release_evidence": False,
        "model": plan["candidate"]["model"],
        "baseline": plan["baseline"],
        "responses": dict(Counter(r["status"] for r in records.values())),
        "overall": _report(left, right),
        "by_domain": by_domain,
    }
    result = {
        "protocol": "trace-comparison-result-v1",
        "plan": digest(plan),
        "responses": digest(list(records.values())),
        "scorer": hashlib.sha256(Path(comparison.__file__).read_bytes()).hexdigest(),
        "report": report,
    }
    path = target / RESULT
    if seal:
        key_resolution._save(path, result)
    if path.is_symlink() or path.read_bytes() != key_resolution._encoded(result):
        raise ValueError("저장된 집계와 재채점 결과가 다릅니다.")
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    steps = parser.add_subparsers(dest="action", required=True)
    for action in ("run", "replay"):
        step = steps.add_parser(action)
        step.add_argument("--draft", type=Path, required=True)
        if action == "run":
            step.add_argument("--weights", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.action == "run":
            capture(args.draft, args.weights)
        report = replay(args.draft, seal=args.action == "run")
    except FileExistsError:
        parser.error("기존 실행이 있습니다. replay로 결과를 확인하세요.")
    except (ImportError, RuntimeError, ValueError, KeyError, OSError, TypeError):
        parser.error("실험 조건, 모델 환경, 원본 또는 완료된 실행 기록을 확인하세요.")
    print(json.dumps(report, sort_keys=True))


if __name__ == "__main__":
    main()
