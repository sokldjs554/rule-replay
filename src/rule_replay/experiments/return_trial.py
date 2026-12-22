"""Run the predeclared 0.5B model on the screened orders without reading labels."""

import argparse
from pathlib import Path

from rule_replay import store
from rule_replay.experiments import policy_capture as cpu
from rule_replay.experiments import policy_focus
from rule_replay.experiments.safeguard import check_prediction
from rule_replay.holdout import return_pool as pool
from rule_replay.holdout.return_screening import verify_round
from rule_replay.models import Policy
from rule_replay.policy.document import digest

MODEL = "0.5B"
ROUND = "5d5f0d586ca0ff17559175776d02605f617c7c8b0cac7453acb8cc34fc4e3999"
KEY = "85c3bed7dd8779b9175a66813d1e1a21c1837ba9e9def449db698266f7ecc55f"


def inputs(folder: Path):
    if pool.commitment() != ROUND or verify_round(folder)["screening"]["status"] != "eligible":
        raise ValueError("고정한 분리 검사를 통과하지 않았습니다.")
    orders = pool._load(folder / "candidates.json", pool.CANDIDATES)
    policies = tuple(Policy.model_validate_json(store.data_file(v)) for v in cpu.VERSIONS)
    if len(orders) != 48 or pool.coverage(orders) != dict.fromkeys(pool.STRATA, 8):
        raise ValueError("평가 주문 구성이 변경됐습니다.")
    return orders, policies


def prompts(orders, policies) -> dict[tuple[str, str], str]:
    return {
        (o.id, p.version): policy_focus.prompt(o.scenario(), p) for o in orders for p in policies
    }


def predictions(capture: cpu.Capture, orders, policies):
    """Validate request bindings and finish all safeguards before joining any labels."""
    if (
        capture.model != MODEL
        or capture.weights_sha256 != cpu.MODELS[MODEL]["sha256"]
        or capture.plan_digest != pool.PLAN
        or cpu.plan_digest(focused=True) != pool.PLAN
        or capture.release_evidence is not False
    ):
        raise ValueError("모델 또는 실행 조건이 변경됐습니다.")
    expected = prompts(orders, policies)
    if len(capture.responses) != len(expected):
        raise ValueError("응답 수가 다릅니다.")
    result = {}
    for row, (key, prompt) in zip(capture.responses, expected.items(), strict=True):
        if (row.case_id, row.version) != key or row.prompt_digest != digest(prompt):
            raise ValueError("응답 순서나 프롬프트가 변경됐습니다.")
        result[key] = cpu.read_answer(row)
    pairs = {}
    for order in orders:
        for policy in policies:
            facts = policy_focus.project(order.scenario(), policy).facts
            key = (order.id, policy.version)
            before = result[key]
            pairs[key] = before, check_prediction(facts, before).outcome
    return pairs


def collect(folder: Path, weights: Path, output: Path) -> None:
    if output.exists() or output.is_symlink():
        raise ValueError("새 경로가 필요합니다. 기존 응답은 덮어쓰지 않습니다.")
    orders, policies = inputs(folder)
    capture = cpu.generate(MODEL, weights, prompts(orders, policies), focused=True)
    predictions(capture, orders, policies)
    with output.open("x", encoding="utf8") as f:
        f.write(capture.model_dump_json(indent=2) + "\n")
    print(f"responses={len(capture.responses)} digest={digest(capture.model_dump(mode='json'))}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("weights", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    collect(args.folder, args.weights, args.output)


if __name__ == "__main__":
    main()
