"""Local 1-nearest-neighbour claim type experiment, isolated from live checks."""

import re
from dataclasses import dataclass
from math import sqrt
from typing import Literal, get_args

from pydantic import TypeAdapter

from rule_replay.checks.grounding import Claim

Intent = Literal["ticket", "refund", "limit", "courtesy", "ambiguous"]


def features(text: str) -> frozenset[str]:
    text = re.sub(r"\[[^\]]+\]", "", text)
    text = re.sub(r"\d+", "#", re.sub(r"[\s.!?。]", "", text))
    return frozenset(text[i : i + n] for n in (2, 3) for i in range(len(text) - n + 1))


@dataclass(frozen=True)
class Neighbour:
    intent: Intent
    example: str
    similarity: float


@dataclass(frozen=True)
class Classifier:
    examples: tuple[tuple[Intent, str, frozenset[str]], ...]

    @classmethod
    def fit(cls, raw: str) -> "Classifier":
        groups = TypeAdapter(dict[Intent, tuple[str, ...]]).validate_json(raw)
        if set(groups) != set(get_args(Intent)) or not all(groups.values()):
            raise ValueError("Incomplete training examples")
        examples = tuple((k, t, features(t)) for k, group in groups.items() for t in group)
        vocabulary = {f for _, _, f in examples}
        if frozenset() in vocabulary or len(vocabulary) != len(examples):
            raise ValueError("Empty or repeated training features")
        return cls(examples)

    def nearest(self, text: str) -> Neighbour:
        terms = features(text)

        def similarity(f: frozenset[str]) -> float:
            return len(terms & f) / sqrt(len(terms) * len(f)) if terms else 0.0

        return max(
            (Neighbour(k, t, similarity(f)) for k, t, f in self.examples),
            key=lambda n: (n.similarity, n.example),
        )


def interpret(text: str, match: Neighbour) -> Claim:
    """The classifier selects a type. Only literal values from the input reach the verifier."""
    if match.similarity < 0.25:
        return Claim("ambiguous")
    if match.intent in ("ticket", "refund"):
        return Claim("completed", action=match.intent)
    if match.intent == "limit":
        values = re.findall(r"([0-9]+)\s*(일|시간)", text)
        citations = re.findall(r"\[([\w/-]+)\]", text)
        if len(values) == 1 and len(citations) <= 1 and text.count("[") == len(citations):
            value, unit = values[0]
            return Claim(
                "limit",
                int(value),
                "calendar_day" if unit == "일" else "elapsed_hour",
                citations[0] if citations else None,
            )
    if match.intent == "courtesy":
        return Claim("courtesy")
    return Claim("ambiguous")


def fallback(text: str, proposed: Claim) -> Claim:
    """Use the local proposal only for a bounded set of affirmative paraphrases."""
    patterns = {
        "ticket": r"(?:고객님의\s*)?반품\s*(?:신청|요청)(?:이|을)?\s*(?:정상\s*)?(?:등록이\s*완료|접수)(?:됐|되었|했)(?:습니다|어요)",
        "refund": r"(?:결제\s*금액\s*)?환불\s*(?:처리)?가?\s*완료(?:됐|되었)(?:습니다|어요)",
        "limit": r"반품\s*(?:신청\s*)?(?:기간|기한)은\s*[0-9]+\s*(?:일|시간)(?:이에요|입니다)(?:\s*\[[\w/-]+\])?",
        "courtesy": r"\W*(?:이용해 주셔서 )?(?:감사합니다|고맙습니다)",
    }
    key = proposed.action if proposed.kind == "completed" else proposed.kind
    if key in patterns and re.fullmatch(patterns[key], text.rstrip(".!。").strip()):
        return proposed
    return Claim("ambiguous")
