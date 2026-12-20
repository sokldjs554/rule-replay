"""A public exercise with fictional IDs, isolated from any private draft."""

from typing import Literal

from rule_replay.holdout.review_blocks import (
    Block,
    Decision,
    ReviewedPair,
    Vote,
    pair_decision,
    review_blocks,
)
from rule_replay.models import Contract


class Demo(Contract):
    scope: Literal["public-exercise"] = "public-exercise"
    release_evidence: Literal[False] = False
    rows: tuple[ReviewedPair, ...]
    decisions: tuple[Decision, ...]
    blocks: tuple[Block, ...]


def sample(a: Vote = "different", b: Vote = "different") -> tuple[ReviewedPair, ...]:
    return (
        ReviewedPair("A", "B", "same", "same"),
        ReviewedPair("C", "B", "same", "same"),
        ReviewedPair("A", "C", a, b),
        ReviewedPair("D", "E", "unsure", "different"),
        ReviewedPair("F", "G", "same", "same"),
        ReviewedPair("H", "I", "different", "different"),
    )


def demo(a: Vote, b: Vote) -> Demo:
    rows = sample(a, b)
    return Demo(
        rows=rows,
        decisions=tuple(pair_decision(r.a, r.b) for r in rows),
        blocks=review_blocks(rows),
    )
