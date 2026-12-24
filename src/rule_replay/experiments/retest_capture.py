"""Run the frozen 0.5B comparison without opening any votes, rulings or answers."""

import argparse
import json
import os
from pathlib import Path

from rule_replay import store
from rule_replay.experiments import deadline_trial, policy_focus, retry_policy
from rule_replay.experiments import policy_capture as cpu
from rule_replay.experiments.safeguard import check_prediction
from rule_replay.holdout import (
    retest_pool,
    retest_protocol,
    retry_protocol,
    retry_review,
    return_key,
)
from rule_replay.models import Policy
from rule_replay.policy.document import digest

FREEZE = "79b6a68490b9975bb64b71bd8f6e7be166cb69e3ac0da89f845c6f049ae43951"


def check_freeze(batch: return_key.Batch, root: Path) -> None:
    path = root / "freeze.json"
    if path.is_symlink() or path.stat().st_size > 4096:
        raise ValueError("잘못된 확정 기록입니다.")
    manifest = json.loads(path.read_text(encoding="utf8"), object_pairs_hook=return_key._unique)
    if (
        digest(manifest) != FREEZE
        or manifest["round"] != batch.source
        or manifest["protocol"] != batch.protocol
    ):
        raise ValueError("확정 기록과 회차가 다릅니다.")


def record(batch: return_key.Batch, root: Path, weights: Path) -> None:
    check_freeze(batch, root)
    policies = tuple(Policy.model_validate_json(store.data_file(v)) for v in cpu.VERSIONS)
    calls = 0
    target = root / "capture.jsonl"
    if retry_review.in_checkout(target) or root.is_symlink():
        raise ValueError("저장소 밖의 비공개 경로가 필요합니다.")
    with open(
        target, "x", encoding="utf8", opener=lambda path, flags: os.open(path, flags, 0o600)
    ) as stream:

        def emit(**entry):
            stream.write(json.dumps(entry, ensure_ascii=False) + "\n")
            stream.flush()
            os.fsync(stream.fileno())

        def call(phase, key, prompt):
            nonlocal calls
            capture = cpu.generate(retry_protocol.MODEL, weights, {key: prompt}, focused=True)
            emit(phase=phase, capture=capture.model_dump(mode="json"))
            calls += 1
            return cpu.read_answer(capture.responses[0])

        emit(protocol=retest_protocol.LOCK, freeze=FREEZE, release_evidence=False)
        for i, order in enumerate(batch.orders, 1):
            scenario = order.scenario()
            for policy in policies:
                key = order.id, policy.version
                facts = policy_focus.project(scenario, policy).facts
                original = call("original", key, policy_focus.prompt(scenario, policy))
                required = check_prediction(facts, original).reason == "inside_denial"
                before = calls

                def ask(
                    key=key, scenario=scenario, policy=policy, required=required, before=before
                ):
                    if not required or calls != before:
                        raise ValueError("허용되지 않은 재질의입니다.")
                    return call("retry", key, deadline_trial.prompt(scenario, policy))

                shadow = retry_policy.reconsider(facts, original, ask)
                if calls - before != int(required):
                    raise ValueError("필요한 재질의가 누락됐습니다.")
                emit(phase="decision", key=key, called=required, shadow=shadow)
            if i % 8 == 0:
                print(i, "orders", calls, "calls", flush=True)
        emit(phase="end", orders=len(batch.orders), calls=calls)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("folder", "previous", "candidates", "root", "weights"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    try:
        batch = retest_pool.load_round(args.folder, args.previous, args.candidates)
        record(batch, args.root, args.weights)
    except (OSError, ValueError, RecursionError, RuntimeError):
        parser.exit(2, "회차, 확정 기록, 모델 및 새 기록 경로를 확인하세요.\n")


if __name__ == "__main__":
    main()
