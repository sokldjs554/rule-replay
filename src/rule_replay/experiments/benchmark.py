"""Fixed single-factor design for the offline clause retrieval benchmark."""

import json
from importlib.resources import files

from rule_replay.models import Policy, Scenario
from rule_replay.policy.document import digest, parse
from rule_replay.policy.semantic import MODEL, REVISION

MODELS = {
    "E5 Small": (MODEL, REVISION),
    "MiniLM L12": (
        "Xenova/paraphrase-multilingual-MiniLM-L12-v2",
        "2c4055b12046f11709e9df2c122e59ffbdc2f900",
    ),
}
BASE = dict(policy="v8", prompt="p12", retrieval="cosine", model="E5 Small")
CONFIGS = {
    "A": BASE | {"policy": "v7"},
    "B": BASE,
    "C": BASE | {"prompt": "p13"},
    "D": BASE | {"retrieval": "hybrid"},
    "E": BASE | {"model": "MiniLM L12"},
}
PAIRS = (("B", "E"), ("A", "B"), ("B", "C"), ("B", "D"))
REPEATS = 3
DATA = files("rule_replay").joinpath("data")


def inputs():
    cases = [
        Scenario.model_validate(raw)
        for raw in json.loads(DATA.joinpath("cases.json").read_text(encoding="utf8"))
    ]
    selected = [case for case in cases if case.intent == "return" and len(case.references) == 1]
    docs = {
        version: parse(
            Policy.model_validate_json(DATA.joinpath(version + ".json").read_text(encoding="utf8"))
        )
        for version in ("v7", "v8")
    }
    fingerprint = digest(
        {
            "cases": [case.model_dump(mode="json") for case in selected],
            "docs": {k: v.digest for k, v in docs.items()},
            "arms": CONFIGS,
            "models": MODELS,
            "repeats": REPEATS,
            "protocol": "top1-v1",
        }
    )
    return selected, docs, fingerprint
