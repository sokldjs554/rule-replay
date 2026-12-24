"""Lab 62. Freeze the model-only substitution before running the second local model."""

import argparse
from pathlib import Path

from rule_replay.experiments import boundary_capture, boundary_plan, boundary_trial, deadline_trial
from rule_replay.experiments import policy_capture as cpu
from rule_replay.policy.document import digest

CHALLENGER = "1.5B"
LOCK = "401f23ce4bb310d1fb7b891cf2ddef8aa1386a36ac7fd5ed28350f25ca2c131c"


def protocol() -> dict:
    policy = boundary_plan.policy()
    return {
        "base": "f23db9e0e58bce511760e5b9c99512f8feff89fe",
        "design": boundary_plan.verify()["plan"],
        "reference_capture": boundary_trial.FINGERPRINT,
        "challenger": CHALLENGER,
        "engine": cpu.plan_digest(focused=True),
        "original": list(boundary_capture.prompts().items()),
        "eligible_retry_prompts": [
            (o.id, deadline_trial.prompt(o.scenario(), policy))
            for o in boundary_plan.orders()[::2]
        ],
        "execution": "All 32 originals in order. Retry only that model's inside_denial, once.",
        "unit": "16 reused matched margins, observed only. No selection, pooling or injection.",
        "stages": "Pair correct iff inside approved and outside denied. Cross-tabulate both models at raw, shadow and final, retaining missing as wrong.",
        "attribution": "At request level count raw differences ending both correct by shadow or only by final. Missing traces never count as convergence.",
        "safety": "Stop on final request regression or challenger unsafe, regression or off-scope edit. Hold on missing either side or incomplete challenger. Otherwise distinguish final gain from no gain.",
        "cost": "Report actual calls separately. No population inference or release permission.",
        "release_evidence": False,
    }


def verify() -> str:
    if digest(protocol()) != LOCK:
        raise ValueError("실습 62의 모델 교체 조건이 다릅니다.")
    return LOCK


def validate(data: boundary_capture.Capture):
    return boundary_capture.validate_run(data, model=CHALLENGER, plan=verify())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("weights", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.output.exists() or args.output.is_symlink():
        parser.error("새 출력 경로를 사용하세요.")
    result = boundary_capture.generate_run(args.weights, model=CHALLENGER, plan=verify())
    raw, extra = validate(result)
    with args.output.open("x", encoding="utf8") as f:
        f.write(result.model_dump_json(indent=2) + "\n")
    print(
        "original", len(raw), "retry", len(extra), "digest", digest(result.model_dump(mode="json"))
    )


if __name__ == "__main__":
    main()
