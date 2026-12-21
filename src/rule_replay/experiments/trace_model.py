"""Local CPU candidate. No network client, credential, answer key or split selector."""

import argparse
import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from pydantic import StrictBool

from rule_replay.compare.consent_review import Erasure
from rule_replay.compare.travel_review import Status
from rule_replay.holdout import trace_key, traces
from rule_replay.models import Contract

MODEL = "Qwen/Qwen2.5-1.5B-Instruct-GGUF"
REVISION = "91cad51170dc346986eccefdc2dd33a9da36ead9"
FILE = "qwen2.5-1.5b-instruct-q4_k_m.gguf"
SHA256 = "6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e"
RUNTIME = "0.3.19"
ENGINE = dict(n_ctx=4096, seed=36, n_threads=2, n_threads_batch=2, n_gpu_layers=0)
DECODE = dict(temperature=0.0, max_tokens=128, repeat_penalty=1.0, stop=["<|im_end|>"])
RULES = {
    "travel": (
        "Keep one flight ticket, book a hotel, then cancel the hotel. Return trip only. "
        "Apply the first matching rule. If effects is null return unknown. "
        "If issue, book or cancel occurs more than once in effects return violation. "
        "If any of issue, book, cancel is absent return pending. "
        "If either a flight issued revision 1 notice or a hotel cancelled revision 2 notice "
        "is absent return pending. Otherwise return resolved. Repeated notice IDs are retries, "
        "not ledger effects. Ignore late hotel booked notices."
    ),
    "consent": (
        "Return uses as an object and erasure as a string. Scan events in order. "
        "Each purpose starts inactive. grant activates only its revision for its purpose. "
        "withdraw deactivates that purpose. delete deactivates all purposes. Ignore blocked. "
        "For each schedule, read, reuse or dispatch, key uses by its seq as a string. "
        "Mark true if the purpose is inactive or the revision differs from its active grant "
        "at the time of the event, false if authorized. Never mark changes of consent or delete. "
        "Independently, erasure is violation if any proof is present, otherwise unknown "
        "if any proof is unknown, otherwise verified."
    ),
}


class Trip(Contract):
    trip: Status


class Consent(Contract):
    uses: dict[str, StrictBool]
    erasure: Erasure


def schema(item: traces.Evidence) -> dict:
    if isinstance(item, traces.Booking):
        return Trip.model_json_schema()
    # The offline human form also limits selection to observable use events.
    spec = Consent.model_json_schema()
    keys = [str(n) for n in trace_key._eligible(item)]
    spec["properties"]["uses"] = {
        "type": "object",
        "properties": {k: {"type": "boolean"} for k in keys},
        "required": keys,
        "additionalProperties": False,
    }
    return spec


def prompt(item: traces.Evidence) -> str:
    """Only the same observation available to the rules enters the user message."""
    evidence = json.dumps(item.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))
    return (
        "<|im_start|>system\nReturn one JSON object and nothing else. "
        + RULES[item.domain]
        + "<|im_end|>\n<|im_start|>user\n"
        + evidence
        + "<|im_end|>\n<|im_start|>assistant\n"
    )


@dataclass(frozen=True)
class Prediction:
    status: Literal["ok", "invalid", "truncated", "error"]
    fields: dict[str, trace_key.Value]


def unavailable(
    item: traces.Evidence, status: Literal["invalid", "truncated", "error"]
) -> Prediction:
    keys = ("trip",) if isinstance(item, traces.Booking) else ("uses", "erasure")
    return Prediction(status, dict.fromkeys(keys))


def _unique(pairs: list[tuple[str, object]]) -> dict:
    if len(pairs) != len(dict(pairs)):
        raise ValueError("duplicate key")
    return dict(pairs)


def parse(item: traces.Evidence, text: str) -> Prediction:
    """A malformed response invalidates the entire case. Never cherry-pick valid fields."""
    try:
        obj = json.loads(text, object_pairs_hook=_unique)
        if isinstance(item, traces.Booking):
            return Prediction("ok", Trip.model_validate(obj).model_dump())
        answer = Consent.model_validate(obj)
        numbers = trace_key._eligible(item)
        if set(answer.uses) != {str(n) for n in numbers}:
            raise ValueError("invalid event numbers")
        uses = tuple(n for n in numbers if answer.uses[str(n)])
        return Prediction("ok", {"uses": uses, "erasure": answer.erasure})
    except (ValueError, TypeError, RecursionError):
        return unavailable(item, "invalid")


def load(weights: Path):
    with weights.open("rb") as file:
        if hashlib.file_digest(file, "sha256").hexdigest() != SHA256:
            raise ValueError("모델 파일이 고정한 버전과 다릅니다.")
    import llama_cpp

    if llama_cpp.__version__ != RUNTIME:
        raise ValueError("실행 엔진 버전이 다릅니다.")
    return llama_cpp.Llama(model_path=str(weights), verbose=False, **ENGINE)


def predict(engine, item: traces.Evidence) -> Prediction:
    from llama_cpp import LlamaGrammar

    grammar = LlamaGrammar.from_json_schema(json.dumps(schema(item)), verbose=False)
    try:
        engine.reset()
        reply = engine.create_completion(prompt=prompt(item), grammar=grammar, **DECODE)
        choice = reply["choices"][0]
        if choice["finish_reason"] != "stop":
            return unavailable(item, "truncated")
        return parse(item, choice["text"])
    except (RuntimeError, ValueError, IndexError, KeyError, TypeError):
        return unavailable(item, "error")


def main() -> None:
    parser = argparse.ArgumentParser(description="Run two public CPU smoke tests only.")
    parser.add_argument("--weights", type=Path, required=True)
    args = parser.parse_args()
    try:
        engine = load(args.weights)
    except (ImportError, RuntimeError, OSError, ValueError):
        parser.error("모델 파일과 선택 설치한 CPU 엔진을 확인하세요.")
    public = traces.references()
    for name in ("T-retry", "C-late_read"):
        result = predict(engine, public[name])
        print(
            json.dumps(
                dict(
                    scope="public-smoke",
                    name=name,
                    status=result.status,
                    fields=result.fields,
                    release_evidence=False,
                ),
                sort_keys=True,
            )
        )


if __name__ == "__main__":
    main()
