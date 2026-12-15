"""Measure warmed local CPU retrieval. This is not a generative agent evaluation."""

import argparse
import json
import platform
import random
from pathlib import Path
from time import perf_counter_ns

import numpy as np
import onnxruntime as ort
from build_semantic import asset
from tokenizers import Tokenizer

from rule_replay.experiments.benchmark import CONFIGS, MODELS, REPEATS, inputs
from rule_replay.policy.document import digest

HASHES = {
    "E5 Small": (
        "0b44a9d7b51c3c62626640cda0e2c2f70fdacdc25bbbd68038369d14ebdf4c39",
        "f80102d3f2a1229f387d3c81909990d8945513e347b0eab049f7de3c6f98c193",
    ),
    "MiniLM L12": (
        "b60b6b43406a48bf3638526314f3d232d97058bc93472ff2de930d43686fa441",
        "66fc00f5f29afcaff34092e1bdd20008ca3918265a82fb9695a551e510cc4ebc",
    ),
}


class Encoder:
    def __init__(self, cache, name):
        cache.mkdir(parents=True, exist_ok=True)
        model, revision = MODELS[name]

        def load(path, idx):
            return str(asset(cache, path, HASHES[name][idx], model=model, revision=revision))

        self.tokenizer = Tokenizer.from_file(load("tokenizer.json", 0))
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 1
        self.session = ort.InferenceSession(
            load("onnx/model_quantized.onnx", 1), opts, providers=["CPUExecutionProvider"]
        )
        self.names = {x.name for x in self.session.get_inputs()}

    def embed(self, text):
        encoded = self.tokenizer.encode(text)
        fields = {
            "input_ids": encoded.ids,
            "attention_mask": encoded.attention_mask,
            "token_type_ids": encoded.type_ids,
        }
        # One query at a time, no padding.
        hidden = self.session.run(
            None, {k: np.asarray([fields[k]], dtype=np.int64) for k in self.names}
        )[0]
        vector = hidden[0].mean(axis=0)
        return vector / np.linalg.norm(vector)


def bigrams(text):
    text = "".join(text.split())
    return set(zip(text, text[1:], strict=False))


def measure(cache):
    cases, docs, source = inputs()
    models = {k: Encoder(cache / ("e5" if k == "E5 Small" else "mini"), k) for k in MODELS}
    indexes = {
        (name, version): [
            (c.key, model.embed("passage: " + c.quote), bigrams(c.quote)) for c in doc.clauses
        ]
        for name, model in models.items()
        for version, doc in docs.items()
    }

    def query(config, question):
        prompt = "반품 기한과 대상 상품을 확인합니다. " if config["prompt"] == "p13" else ""
        text = prompt + question
        vec = models[config["model"]].embed("query: " + text)
        scores = {}
        for key, passage, grams in indexes[config["model"], config["policy"]]:
            score = float(vec @ passage)
            if config["retrieval"] == "hybrid":
                terms = bigrams(text)
                score += len(terms & grams) / len(terms | grams)
            scores[key] = score
        return max(scores, key=scores.get)

    for config in CONFIGS.values():
        query(config, "반품할 수 있나요?")
    rng = random.Random(42)
    observations = []
    for repeat in range(REPEATS):
        tasks = [(arm, case) for case in cases for arm in CONFIGS]
        rng.shuffle(tasks)
        for arm, case in tasks:
            start = perf_counter_ns()
            prediction = query(CONFIGS[arm], case.question)
            elapsed = perf_counter_ns() - start
            observations.append(
                dict(
                    arm=arm,
                    case_id=case.id,
                    repeat=repeat,
                    prediction=prediction,
                    latency_us=round(elapsed / 1000),
                )
            )
    payload = dict(
        source=source,
        runtime=f"ONNX Runtime {ort.__version__} · CPU {platform.machine()} · 1 thread",
        observations=observations,
    )
    return dict(**payload, digest=digest(payload))


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--cache-dir", type=Path, required=True)
    cli.add_argument("--output", type=Path, required=True)
    args = cli.parse_args()
    args.output.write_text(
        json.dumps(measure(args.cache_dir), indent=2, ensure_ascii=False) + "\n", encoding="utf8"
    )
