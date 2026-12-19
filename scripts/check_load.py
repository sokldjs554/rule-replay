"""One request per client. Keep these controls separate from five-minute stages."""

import argparse
import json
import os
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from measure_load import isolated_env, stage

from rule_replay.experiments.benchmark import inputs


def retrieval(cache):
    from measure_retrieval import Encoder

    encoder = Encoder(cache / "e5", "E5 Small")
    cases, docs, _ = inputs()
    case = next(c for c in cases if c.id == "R10")
    vectors = [(c.key, encoder.embed("passage: " + c.quote)) for c in docs["v8"].clauses]

    def check():
        query = encoder.embed("query: " + case.question)
        winner = max(vectors, key=lambda pair: float(query @ pair[1]))[0]
        if winner != case.references[0]:
            raise RuntimeError("Unexpected retrieved clause for R10")

    return check


def probe(cache=None):
    model = retrieval(cache) if cache else None
    # The five setup calls also count towards the registry limit.
    rpm = 100 if model else 10
    with TemporaryDirectory() as tmp, patch.dict(os.environ, isolated_env()):
        rows, counts = stage(tmp, 20, 30, rpm=rpm, once=True, model=model)
    return dict(
        mode="e5" if model else "limit",
        rpm=rpm,
        **counts,
        statuses=dict(Counter(r[5] for r in rows)),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--cache-dir", type=Path, help="Use E5 Small instead of probing rate limits"
    )
    args = parser.parse_args()
    print(json.dumps(probe(args.cache_dir), sort_keys=True))
