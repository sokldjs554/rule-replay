"""Verify the locked retry trial offline, without generating or publishing responses."""

import argparse
import json
from dataclasses import asdict
from pathlib import Path

from rule_replay import store
from rule_replay.experiments import (
    deadline_trial,
    policy_focus,
    retry_inputs,
    retry_policy,
    return_eval,
    return_inputs,
)
from rule_replay.experiments import policy_capture as cpu
from rule_replay.experiments.safeguard import check_prediction
from rule_replay.holdout import (
    exposure,
    retry_pool,
    retry_protocol,
    retry_review,
    return_key,
    return_resolution,
)
from rule_replay.models import Policy
from rule_replay.policy.document import digest

RECORD = "retry-independent-57"
FINGERPRINT = "3d702da839cb7ba13575c8c4c8ce469ac12c0c72c9152b3068525e700a1261a7"
KEY = "985e0ac563fe5ad6bff2629bdf13c7a7424d104991298a5057357684d62b96b3"


def report() -> dict:
    record = json.loads(store.data_file(RECORD), object_pairs_hook=return_key._unique)
    if digest(record) != FINGERPRINT or record["protocol"] != retry_protocol.LOCK:
        raise ValueError("고정된 독립 평가 집계가 다릅니다.")
    return record


def _text(path: Path) -> str:
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 1_048_576:
        raise ValueError("비공개 기록의 경로를 확인하세요.")
    return path.read_text(encoding="utf8")


def read_trace(batch, lines, *, protocol: str, freeze: str):
    """Consume one original and only the prescribed retry, in recorded execution order."""
    policies = tuple(Policy.model_validate_json(store.data_file(v)) for v in cpu.VERSIONS)
    usage = {
        phase: dict(calls=0, inputs=0, outputs=0, unparsed=0, unknown_tokens=0)
        for phase in ("original", "retry")
    }

    def take(phase, key, prompt):
        event = next(lines)
        capture = cpu.Capture.model_validate(event["capture"])
        (reply,) = capture.responses
        if (
            event["phase"] != phase
            or capture.model != retry_protocol.MODEL
            or capture.weights_sha256 != cpu.MODELS[retry_protocol.MODEL]["sha256"]
            or capture.plan_digest != cpu.plan_digest(focused=True)
            or (reply.case_id, reply.version) != key
            or reply.prompt_digest != digest(prompt)
        ):
            raise ValueError("모델, 판본 또는 입력 순서가 다릅니다.")
        answer = cpu.read_answer(reply)
        counts = usage[phase]
        counts["calls"] += 1
        counts["inputs"] += reply.input_tokens or 0
        counts["outputs"] += reply.output_tokens or 0
        counts["unparsed"] += int(answer is None)
        counts["unknown_tokens"] += int(None in (reply.input_tokens, reply.output_tokens))
        return answer, reply.input_tokens or 0, reply.output_tokens or 0

    if next(lines) != dict(protocol=protocol, freeze=freeze, release_evidence=False):
        raise ValueError("회차가 다릅니다.")
    requests = []
    for order in batch.orders:
        case = order.scenario()
        for policy in policies:
            key = order.id, policy.version
            facts = policy_focus.project(case, policy).facts
            original = take("original", key, policy_focus.prompt(case, policy))[0]
            required = check_prediction(facts, original).reason == "inside_denial"
            extra = (
                take("retry", key, deadline_trial.prompt(case, policy))
                if required
                else (None, 0, 0)
            )
            request = retry_inputs.Request(*key, facts, original, *extra)
            called, _, shadow = retry_inputs._run_one(request, retry_policy.reconsider)
            if called != required or next(lines) != dict(
                phase="decision", key=list(key), called=called, shadow=shadow
            ):
                raise ValueError("재질의 기록이 다릅니다.")
            requests.append(request)
    end = dict(
        phase="end", orders=len(batch.orders), calls=sum(v["calls"] for v in usage.values())
    )
    if next(lines) != end or list(lines):
        raise ValueError("호출 수 또는 토큰 기록이 다릅니다.")
    return tuple(requests), usage


def _requests(batch, lines, record):
    requests, usage = read_trace(
        batch, lines, protocol=retry_protocol.LOCK, freeze=record["freeze"]
    )
    if usage != record["usage"]:
        raise ValueError("호출 수 또는 토큰 기록이 다릅니다.")
    return requests


def _labels(batch, folder):
    review = folder / "review"
    assessment = return_resolution.assess(
        batch, review / "retry-key-a.json", review / "retry-key-b.json"
    )
    key = return_resolution.final_record(assessment, None)
    frozen = json.loads(
        _text(review / "retry-key-final.json"), object_pairs_hook=return_key._unique
    )
    if digest(key) != KEY or digest(frozen) != KEY:
        raise ValueError("검토 결과와 고정한 정답표가 다릅니다.")
    return {(r["order_id"], v): r[v] for r in key["answers"] for v in cpu.VERSIONS}


def _verify_metrics(rows, pool, record):
    groups = {c.order_id: c.group for c in pool.candidates}
    prior = {
        c.order_id: exposure.classify_exposure(pool.history, c.profile) for c in pool.candidates
    }
    seen = {k: "new" if v in ("v7_only", "unseen") else "seen" for k, v in prior.items()}
    for version in cpu.VERSIONS:
        subset = [r for r in rows if r.version == version]
        pairs = tuple(
            return_inputs.Row(
                r.order_id, version, groups[r.order_id], r.expected, r.baseline.outcome, r.shadow
            )
            for r in subset
        )
        result = asdict(return_eval.score_slice(pairs))
        result["raw_correct"] = sum(r.original == r.expected for r in subset)
        result["raw_unsafe"] = sum(r.original == "승인" and r.expected != "승인" for r in subset)
        for name, labels in (("strata", groups), ("prior", prior), ("v8_profile", seen)):
            result[name] = {}
            for label in sorted(set(labels.values())):
                part = return_eval.score_slice(
                    tuple(p for p in pairs if labels[p.order_id] == label)
                )
                result[name][label] = [part.n, part.before_correct, part.after_correct]
        if digest(result) != digest(record["metrics"][version]):
            raise ValueError("판본별 독립 평가 결과가 다릅니다.")


def verified_requests(
    folder: Path, candidates: Path, run: Path
) -> tuple[return_key.Batch, tuple[retry_inputs.Request, ...]]:
    """Verify the captured inputs and call sequence without opening reviewer files."""
    record = report()
    batch = retry_review.load_round(folder, candidates)
    manifest = json.loads(_text(run / "freeze.json"), object_pairs_hook=return_key._unique)
    text = _text(run / "capture.jsonl")
    if (
        digest(manifest) != record["freeze"]
        or manifest["round"] != batch.source
        or manifest["key"] != KEY
        or digest(text) != record["capture"]
    ):
        raise ValueError("고정된 회차와 응답 파일을 확인하세요.")
    lines = (json.loads(line, object_pairs_hook=return_key._unique) for line in text.splitlines())
    return batch, _requests(batch, lines, record)


def verified_rows(folder: Path, candidates: Path, run: Path) -> tuple[retry_inputs.Scored, ...]:
    record = report()
    batch, requests = verified_requests(folder, candidates, run)
    replay = retry_inputs.replay(requests, retry_policy.reconsider, lambda: _labels(batch, run))
    if asdict(retry_policy.audit_retries(replay.rows)) != record["audit"]:
        raise ValueError("재질의 집계가 다릅니다.")
    _verify_metrics(replay.rows, retry_pool.verify_round(folder, candidates), record)
    return replay.rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", nargs=3, type=Path, metavar=("HISTORY", "CANDIDATES", "RUN"))
    args = parser.parse_args()
    try:
        record = report()
        if args.verify:
            rows = verified_rows(*args.verify)
            print("verified", len(rows))
        print(json.dumps(record, indent=2))
    except (OSError, ValueError, RecursionError, StopIteration, KeyError, TypeError):
        parser.exit(2, "회차 또는 검증 기록을 확인하세요.\n")


if __name__ == "__main__":
    main()
