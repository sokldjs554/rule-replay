"""실습 33. 두 검토자의 판단을 합치고 함께 검토할 실행 묶음을 찾는다."""

from dataclasses import dataclass
from typing import Literal

from rule_replay.holdout.trace_review import ReviewedPair, Vote

Decision = Literal["same", "different", "pending"]
Reason = Literal["same", "pending", "conflict"]


@dataclass(frozen=True)
class Block:
    members: tuple[str, ...]
    reason: Reason


def pair_decision(a: Vote, b: Vote) -> Decision:
    """두 의견을 합친다. 잘못된 값은 ValueError로 거부한다."""
    raise NotImplementedError("실습 33-1")


def review_blocks(rows: tuple[ReviewedPair, ...]) -> tuple[Block, ...]:
    """같은 사례로 합의한 연결을 따라 묶고 재검토가 필요한 이유를 기록한다."""
    raise NotImplementedError("실습 33-2")
