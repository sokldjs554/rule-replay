"""Measure both v8 clause scores on CPU, separately from the historical timing capture."""

import argparse
import json
import platform
import random
from pathlib import Path

import numpy as np
import onnxruntime as ort
import tokenizers
from measure_retrieval import Encoder

from rule_replay.experiments.benchmark import CONFIGS, REPEATS, inputs
from rule_replay.policy.document import digest


def measure(cache: Path):
    cases, docs, source = inputs()
    encoders = {
        arm: Encoder(cache / directory, CONFIGS[arm]["model"])
        for arm, directory in (("B", "e5"), ("E", "mini"))
    }
    indexes = {
        arm: {c.key: model.embed("passage: " + c.quote) for c in docs["v8"].clauses}
        for arm, model in encoders.items()
    }
    for model in encoders.values():
        model.embed("query: 반품할 수 있나요?")
    rng = random.Random(42)
    rows = []
    for repeat in range(REPEATS):
        jobs = [(arm, case) for arm in encoders for case in cases]
        rng.shuffle(jobs)
        for arm, case in jobs:
            query = encoders[arm].embed("query: " + case.question)
            scores = {
                key: round(float(query @ vector) * 1_000_000)
                for key, vector in indexes[arm].items()
            }
            rows.append(dict(arm=arm, case_id=case.id, repeat=repeat, **scores))
    payload = dict(
        version="clause-scores-v1",
        source=source,
        runtime=f"ONNX Runtime {ort.__version__} · CPU {platform.machine()} · 1 thread",
        numpy=np.__version__,
        tokenizers=tokenizers.__version__,
        observations=rows,
    )
    return dict(**payload, digest=digest(payload))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.write_text(
        json.dumps(measure(args.cache_dir), indent=2, ensure_ascii=False) + "\n", encoding="utf8"
    )
