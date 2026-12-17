"""One offline CPU pass. Compare each candidate to its nearest cross-split neighbor."""

import argparse
from pathlib import Path

import numpy as np
import onnxruntime as ort
from build_semantic import asset
from tokenizers import Tokenizer

from rule_replay import db
from rule_replay.holdout import packet, transition_round


def match(items, known, cache):
    cache.mkdir(parents=True, exist_ok=True)
    tokenizer = Tokenizer.from_file(
        str(
            asset(
                cache,
                "tokenizer.json",
                "0b44a9d7b51c3c62626640cda0e2c2f70fdacdc25bbbd68038369d14ebdf4c39",
            )
        )
    )
    tokenizer.enable_padding(pad_id=tokenizer.token_to_id("<pad>"), pad_token="<pad>")
    model = asset(
        cache,
        "onnx/model_quantized.onnx",
        "f80102d3f2a1229f387d3c81909990d8945513e347b0eab049f7de3c6f98c193",
    )
    options = ort.SessionOptions()
    options.intra_op_num_threads = 1
    session = ort.InferenceSession(str(model), options, providers=["CPUExecutionProvider"])
    rows = [(x.case.id, x.split, x.case.question) for x in items] + [
        (k, "dev", text) for k, text in sorted(known.items())
    ]
    data = tokenizer.encode_batch(["query: " + text for _, _, text in rows])
    mask = np.array([v.attention_mask for v in data], dtype=np.int64)
    (hidden,) = session.run(
        None,
        {
            "input_ids": np.array([v.ids for v in data], dtype=np.int64),
            "attention_mask": mask,
            "token_type_ids": np.zeros_like(mask),
        },
    )
    vectors = (hidden * mask[..., None]).sum(1)
    vectors /= np.linalg.norm(vectors, axis=1, keepdims=True)
    scores = vectors @ vectors.T
    results = []
    for i, item in enumerate(items):
        other = max(
            (j for j, row in enumerate(rows) if row[1] != item.split), key=lambda j: scores[i, j]
        )
        results.append(
            packet.Match(
                case_id=item.case.id,
                other=rows[other][0],
                cosine=round(float(scores[i, other]), 6),
            )
        )
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--cache-dir", type=Path, default=Path(".cache/rule-replay-e5"))
    parser.add_argument(
        "--transition-after",
        type=Path,
        nargs="+",
        metavar="PRIOR_DIR",
        help="Build a paired transition round against all previous frozen packets",
    )
    args = parser.parse_args()

    def matcher(items, known):
        return match(items, known, args.cache_dir)

    with db.make_engine().begin() as conn:
        if args.transition_after:
            data = transition_round.prepare(conn, args.transition_after, matcher)
            result = packet.write_packet(conn, args.directory, data)
        else:
            result = packet.export(conn, args.directory, matcher)
    print(result)
