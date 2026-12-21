"""Single-pass v2 calibration against the sealed v1 responses, with model-free replay."""

import argparse
import hashlib
import json
import sys
from collections import Counter
from dataclasses import asdict, replace
from pathlib import Path

from rule_replay.experiments import (
    comparison,
    decisions,
    trace_model,
    trace_prompt,
    trace_prompt_plan,
    trace_run,
)
from rule_replay.holdout import key_resolution, trace_calibration
from rule_replay.holdout.trace_scoring import Trial
from rule_replay.policy.document import digest

RUN = "trace-comparison-run-v2"


def _inputs(folder: Path):
    plan = trace_prompt_plan.check(folder)
    prior, ordered = trace_run._inputs(folder)
    requests = [
        digest([key, trace_prompt.prompt(item), trace_model.schema(item)]) for key, item in ordered
    ]
    if digest(prior) != plan["prior_plan"] or requests != plan["requests"]:
        raise ValueError("기존 기록 또는 고정된 요청과 다릅니다.")
    return plan, prior, ordered


def capture(folder: Path, weights: Path) -> None:
    target = folder / RUN
    if target.exists() or target.is_symlink():
        raise FileExistsError("기존 실행이 있습니다.")
    plan, _, ordered = _inputs(folder)
    engine = trace_model.load(weights)
    target.mkdir(mode=0o700)
    for i, (_, item) in enumerate(ordered):
        response = trace_prompt.predict(engine, item)
        key_resolution._save(
            target / f"{i:03}.json",
            {"plan": digest(plan), "request": plan["requests"][i], **asdict(response)},
        )
        print(f"{i + 1}/{len(ordered)}", file=sys.stderr, flush=True)


def _report(left: tuple[Trial, ...], right: tuple[Trial, ...]) -> dict:
    return {
        "v1": trace_run._totals(left),
        "v2": trace_run._totals(right),
        "comparison": asdict(comparison.compare_runs(left, right)),
        "decisions": asdict(decisions.summarize_decisions(left, right)),
    }


def replay(folder: Path, *, seal: bool = False) -> dict:
    plan, prior, ordered = _inputs(folder)
    target = folder / RUN
    files = {f"{i:03}.json" for i in range(len(ordered))}
    if target.is_symlink() or {p.name for p in target.iterdir()} - {trace_run.RESULT} != files:
        raise ValueError("후보 실행 기록이 누락되거나 추가되었습니다.")
    base = folder / trace_run.RUN
    old = {k: trace_run._read(base, prior, i, item) for i, (k, item) in enumerate(ordered)}
    sealed = (base / trace_run.RESULT).read_bytes()
    if (
        hashlib.sha256(sealed).hexdigest() != plan["prior_result"]
        or digest(list(old.values())) != json.loads(sealed)["responses"]
    ):
        raise ValueError("기준 응답이 변경되었습니다.")
    new = {k: trace_run._read(target, plan, i, item) for i, (k, item) in enumerate(ordered)}
    rows = trace_calibration.prepare(folder)
    if {r.case_id for r in rows} != set(old) or trace_prompt_plan.check(folder) != plan:
        raise ValueError("채점 중 입력이 바뀌었습니다.")

    def trials(records):
        return tuple(replace(r, actual=records[r.case_id]["fields"][r.field]) for r in rows)

    left, right = trials(old), trials(new)
    domains = {}
    for name, travel in (("travel", True), ("consent", False)):
        domains[name] = _report(
            tuple(r for r in left if (r.field == "trip") == travel),
            tuple(r for r in right if (r.field == "trip") == travel),
        )
    report = {
        "scope": "calibration",
        "model": plan["candidate"]["model"],
        "factor": plan["factor"],
        "release_evidence": False,
        "responses": dict(Counter(r["status"] for r in new.values())),
        "overall": _report(left, right),
        "by_domain": domains,
    }
    result = {
        "protocol": "trace-comparison-result-v2",
        "plan": digest(plan),
        "responses": digest(list(new.values())),
        "scorer": hashlib.sha256(Path(decisions.__file__).read_bytes()).hexdigest(),
        "report": report,
    }
    path = target / trace_run.RESULT
    if seal:
        key_resolution._save(path, result)
    if path.is_symlink() or path.read_bytes() != key_resolution._encoded(result):
        raise ValueError("재채점 결과가 저장된 집계와 다릅니다.")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    for action in ("run", "replay"):
        step = actions.add_parser(action)
        step.add_argument("--draft", type=Path, required=True)
        if action == "run":
            step.add_argument("--weights", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.action == "run":
            capture(args.draft, args.weights)
        report = replay(args.draft, seal=args.action == "run")
    except FileExistsError:
        parser.error("기존 회차를 보존합니다. 완료된 회차는 replay로 확인하세요.")
    except (OSError, ValueError, KeyError, TypeError, ImportError, RuntimeError):
        parser.error("고정 조건, 보정 자료, 모델과 두 회차 기록을 확인하세요.")
    print(json.dumps(report, sort_keys=True))


if __name__ == "__main__":
    main()
