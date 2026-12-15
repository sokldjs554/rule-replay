"""Offline E5 scores for two fixed subject queries over the synthetic questions."""

import json
from functools import cache
from importlib.resources import files

from rule_replay.models import Scenario
from rule_replay.policy.document import digest

MODEL = "Xenova/multilingual-e5-small"
REVISION = "761b726dd34fb83930e26aab4e9ac3899aa1fa78"
QUERIES = {
    "general": "일반 상품은 언제까지 반품을 신청할 수 있나요?",
    "fresh": "신선식품의 품질 문제로 반품할 수 있는 기간은 얼마인가요?",
}
TOP_K = 4


def search_digest(cases: list[Scenario]) -> str:
    return digest(
        {
            "model": MODEL,
            "revision": REVISION,
            "queries": QUERIES,
            "questions": sorted((c.id, c.question) for c in cases),
        }
    )


@cache
def load_index() -> dict | None:
    path = files("rule_replay").joinpath("data", "semantic.json")
    try:
        return json.loads(path.read_text(encoding="utf8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return None


def semantic_hits(cases: list[Scenario], subjects: set[str]) -> list[str] | None:
    """Reject stale inputs. Never rank a subset with an index for a different corpus."""
    index = load_index()
    if not isinstance(index, dict) or index.get("digest") != search_digest(cases):
        return None
    scores = index.get("scores")
    if not isinstance(scores, dict) or index.get("scores_digest") != digest(scores):
        return None
    ids = {c.id for c in cases}
    hits = []
    for subject in sorted(subjects):
        ranks = scores.get(subject)
        if not isinstance(ranks, dict) or set(ranks) != ids:
            return None
        if not all(type(v) is float and -1 <= v <= 1 for v in ranks.values()):
            return None
        hits.extend(sorted(ids, key=lambda k: (-ranks[k], k))[:TOP_K])
    return hits
