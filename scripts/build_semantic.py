"""Build a small score cache entirely on CPU. Only model assets are downloaded."""

import argparse
import hashlib
import json
import urllib.request
from pathlib import Path

import numpy as np
import onnxruntime as ort
from tokenizers import Tokenizer

from rule_replay.models import Scenario
from rule_replay.policy.document import digest
from rule_replay.policy.semantic import MODEL, QUERIES, REVISION, search_digest

DATA = Path(__file__).resolve().parents[1] / "src" / "rule_replay" / "data"


def asset(
    cache_dir: Path, name: str, sha: str, *, model: str = MODEL, revision: str = REVISION
) -> Path:
    path = cache_dir / Path(name).name
    if not path.exists():
        url = f"https://huggingface.co/{model}/resolve/{revision}/{name}"
        with urllib.request.urlopen(url, timeout=120) as response:
            data = response.read()
        if hashlib.sha256(data).hexdigest() != sha:
            raise ValueError(f"Downloaded asset checksum mismatch: {name}")
        path.write_bytes(data)
    with path.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != sha:
            raise ValueError(f"Cached asset checksum mismatch: {name}")
    return path


def build(cache_dir: Path, output: Path) -> None:
    cache_dir.mkdir(parents=True, exist_ok=True)
    tokenizer = Tokenizer.from_file(
        str(
            asset(
                cache_dir,
                "tokenizer.json",
                "0b44a9d7b51c3c62626640cda0e2c2f70fdacdc25bbbd68038369d14ebdf4c39",
            )
        )
    )
    tokenizer.enable_truncation(max_length=512)
    tokenizer.enable_padding(pad_id=tokenizer.token_to_id("<pad>"), pad_token="<pad>")
    model = asset(
        cache_dir,
        "onnx/model_quantized.onnx",
        "f80102d3f2a1229f387d3c81909990d8945513e347b0eab049f7de3c6f98c193",
    )
    options = ort.SessionOptions()
    options.intra_op_num_threads = 1
    session = ort.InferenceSession(str(model), options, providers=["CPUExecutionProvider"])
    cases = [
        Scenario.model_validate(c)
        for c in json.loads((DATA / "cases.json").read_text(encoding="utf8"))
    ]
    cases.sort(key=lambda c: c.id)
    texts = ["query: " + q for q in QUERIES.values()] + ["passage: " + c.question for c in cases]
    encoded = tokenizer.encode_batch(texts)
    mask = np.array([e.attention_mask for e in encoded], dtype=np.int64)
    (hidden,) = session.run(
        None,
        {
            "input_ids": np.array([e.ids for e in encoded], dtype=np.int64),
            "attention_mask": mask,
            "token_type_ids": np.array([e.type_ids for e in encoded], dtype=np.int64),
        },
    )
    weights = mask[..., None]
    pooled = (hidden * weights).sum(axis=1) / weights.sum(axis=1)
    unit = pooled / np.linalg.norm(pooled, axis=1, keepdims=True)
    scores = {
        subject: {
            c.id: round(float(unit[i] @ unit[j]), 6)
            for j, c in enumerate(cases, start=len(QUERIES))
        }
        for i, subject in enumerate(QUERIES)
    }
    index = {"digest": search_digest(cases), "scores_digest": digest(scores), "scores": scores}
    output.write_text(json.dumps(index, indent=2) + "\n", encoding="utf8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--cache-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=DATA / "semantic.json")
    args = parser.parse_args()
    build(args.cache_dir, args.output)
