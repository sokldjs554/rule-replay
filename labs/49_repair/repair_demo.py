"""Inspect two input variants within a model, offline."""

import argparse
import json
from dataclasses import asdict

from repair import assess_repair, summarize_repairs

from rule_replay.experiments.policy_capture import MODELS
from rule_replay.experiments.repair_inputs import recorded_trials


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", choices=MODELS)
    parser.add_argument("--check", action="store_true", help="직접 작성한 두 함수 실행")
    args = parser.parse_args()
    for model in (args.model,) if args.model else MODELS:
        trials = recorded_trials(model)
        print(f"\n{model} · 공개 개발 주문 · r1 초안 · 배포 근거로 사용 불가")
        print("주문 | 정답 v7 → v8 | 기존 입력 v7 → v8 | 변경 입력 v7 → v8")
        for trial in trials:
            a, b = trial.before, trial.after
            print(
                f"{a.case_id}  |  {a.expected_old} → {a.expected_new}     |  "
                f"{a.old or '미응답'} → {a.new or '미응답'}         |  "
                f"{b.old or '미응답'} → {b.new or '미응답'}"
            )
            if args.check:
                print("    ", assess_repair(trial))
        if args.check:
            print(json.dumps(asdict(summarize_repairs(trials)), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
