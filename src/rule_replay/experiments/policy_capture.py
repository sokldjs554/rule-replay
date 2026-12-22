"""Frozen CPU experiment on public return requests. The generator never reads the answer key."""

import argparse
import hashlib
import json
from contextlib import closing
from pathlib import Path
from typing import Literal

from pydantic import StrictInt

from rule_replay import store
from rule_replay.experiments import policy_focus
from rule_replay.models import KST, Contract, Outcome, Policy, Scenario
from rule_replay.policy.document import digest

MODELS = {
    "0.5B": {
        "repo": "Qwen/Qwen2.5-0.5B-Instruct-GGUF",
        "revision": "9217f5db79a29953eb74d5343926648285ec7e67",
        "file": "qwen2.5-0.5b-instruct-q4_k_m.gguf",
        "sha256": "74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db",
    },
    "1.5B": {
        "repo": "Qwen/Qwen2.5-1.5B-Instruct-GGUF",
        "revision": "91cad51170dc346986eccefdc2dd33a9da36ead9",
        "file": "qwen2.5-1.5b-instruct-q4_k_m.gguf",
        "sha256": "6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e",
    },
}
RUNTIME = "0.3.19"
ENGINE = dict(n_ctx=2048, seed=48, n_threads=2, n_threads_batch=2, n_gpu_layers=0)
DECODE = dict(temperature=0.0, max_tokens=32, repeat_penalty=1.0, stop=["<|im_end|>"])
VERSIONS = ("v7", "v8")
SYSTEM = """반품 신청을 주어진 정책 한 판본만으로 판정하세요.
일반 상품은 한국 시간 기준 구매 후 달력 일수, 신선식품 품질 문제는 수령 후 실제 경과 초를 사용하세요.
1시간은 3600초입니다. 이내는 경계값을 포함합니다. 기한 안이면 승인, 넘으면 거절입니다.
단, 시행일 전에 구매한 주문의 소급 적용이 미정이면 검토입니다.
JSON 객체 하나로 답하세요. decision 값은 승인, 거절, 검토 중 하나입니다."""


class Answer(Contract):
    decision: Outcome


class Response(Contract):
    case_id: str
    version: Literal["v7", "v8"]
    prompt_digest: str
    finish: Literal["stop", "length", "error"]
    text: str
    input_tokens: StrictInt | None
    output_tokens: StrictInt | None


class Capture(Contract):
    model: Literal["0.5B", "1.5B"]
    weights_sha256: str
    plan_digest: str
    release_evidence: Literal[False]
    responses: tuple[Response, ...]


def plan_digest(*, focused: bool = False) -> str:
    if focused:
        return digest(
            [
                MODELS,
                RUNTIME,
                ENGINE,
                DECODE,
                policy_focus.SYSTEM,
                Answer.model_json_schema(),
                "focus-v1",
            ]
        )
    return digest([MODELS, RUNTIME, ENGINE, DECODE, SYSTEM, Answer.model_json_schema()])


def prompt(order: Scenario, policy: Policy) -> str:
    purchase = order.purchase.astimezone(KST).date()
    requested = order.requested.astimezone(KST).date()
    evidence = {
        "정책": policy.text,
        "시행일": policy.effective_from.isoformat(),
        "이전 주문 적용": {
            "existing_orders": "적용",
            "unspecified": "미정",
            "new_orders_only": "미적용",
        }[policy.transition],
        "상품": "일반 상품" if order.product == "general" else "신선식품 품질 문제",
        "구매일": purchase.isoformat(),
        "구매 후 달력 일수": (requested - purchase).days,
        "수령 후 경과 초": int((order.requested - order.receipt).total_seconds()),
        "질문": order.question,
    }
    payload = json.dumps(evidence, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return f"<|im_start|>system\n{SYSTEM}<|im_end|>\n<|im_start|>user\n{payload}<|im_end|>\n<|im_start|>assistant\n"


def requests(*, focused: bool = False) -> dict[tuple[str, str], str]:
    render = policy_focus.prompt if focused else prompt
    cases = [Scenario.model_validate(c) for c in json.loads(store.data_file("cases"))]
    policies = [Policy.model_validate_json(store.data_file(v)) for v in VERSIONS]
    return {
        (c.id, p.version): render(c, p) for c in cases if c.intent == "return" for p in policies
    }


def read_answer(row: Response) -> Outcome | None:
    if row.finish != "stop":
        return None
    try:
        obj = json.loads(
            row.text, object_pairs_hook=lambda pairs: dict(pairs) if len(pairs) == 1 else None
        )
        return Answer.model_validate(obj).decision
    except (ValueError, RecursionError):
        return None


def run(model: str, path: Path, *, focused: bool = False) -> Capture:
    return generate(model, path, requests(focused=focused), focused=focused)


def generate(
    model: str, path: Path, prompts: dict[tuple[str, str], str], *, focused: bool
) -> Capture:
    """Run the same pinned engine on an explicit, label-free set of requests."""
    with path.open("rb") as stream:
        sha = hashlib.file_digest(stream, "sha256").hexdigest()
    if sha != MODELS[model]["sha256"]:
        raise ValueError("고정된 모델과 파일이 다릅니다.")
    import llama_cpp

    if llama_cpp.__version__ != RUNTIME:
        raise ValueError("llama-cpp-python 판본을 확인하세요.")
    schema = json.dumps(Answer.model_json_schema(), ensure_ascii=False)
    rows = []
    with closing(llama_cpp.Llama(model_path=str(path), verbose=False, **ENGINE)) as engine:
        for (case_id, version), text in prompts.items():
            grammar = llama_cpp.LlamaGrammar.from_json_schema(schema, verbose=False)
            engine.reset()
            try:
                reply = engine.create_completion(prompt=text, grammar=grammar, **DECODE)
                choice = reply["choices"][0]
                usage = reply["usage"]
                data = dict(
                    finish=choice["finish_reason"],
                    text=choice["text"],
                    input_tokens=usage["prompt_tokens"],
                    output_tokens=usage["completion_tokens"],
                )
            except (RuntimeError, ValueError, IndexError, KeyError, TypeError):
                data = dict(finish="error", text="", input_tokens=None, output_tokens=None)
            rows.append(
                Response(case_id=case_id, version=version, prompt_digest=digest(text), **data)
            )
    return Capture(
        model=model,
        weights_sha256=sha,
        plan_digest=plan_digest(focused=focused),
        release_evidence=False,
        responses=tuple(rows),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", choices=MODELS, required=True)
    parser.add_argument("--weights", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument(
        "--focused", action="store_true", help="실습 49 단일 조항과 단위 정규화 입력"
    )
    args = parser.parse_args()
    if args.out.exists():
        parser.error("새 출력 경로를 지정하세요.")
    result = run(args.model, args.weights, focused=args.focused)
    with args.out.open("x", encoding="utf8") as stream:
        stream.write(result.model_dump_json(indent=2) + "\n")


if __name__ == "__main__":
    main()
