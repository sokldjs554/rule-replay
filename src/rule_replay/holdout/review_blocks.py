"""실습 33. 두 검토자의 판단을 합치고 함께 검토할 실행 묶음을 찾는다."""

from collections import defaultdict
from dataclasses import dataclass
from typing import Literal

Vote = Literal["same", "different", "unsure"]
Decision = Literal["same", "different", "pending"]
Reason = Literal["same", "pending", "conflict"]


@dataclass(frozen=True)
class ReviewedPair:
    left: str
    right: str
    a: Vote
    b: Vote


@dataclass(frozen=True)
class Block:
    members: tuple[str, ...]
    reason: Reason


def pair_decision(a: Vote, b: Vote) -> Decision:
    """두 의견을 합친다. 잘못된 값은 ValueError로 거부한다."""
    valid = ("same", "different", "unsure")
    if a not in valid or b not in valid:
        raise ValueError("허용되지 않은 검토 의견입니다.")
    if a == b == "same":
        return "same"
    if a == b == "different":
        return "different"
    return "pending"


def review_blocks(rows: tuple[ReviewedPair, ...]) -> tuple[Block, ...]:
    """같은 사례로 합의한 연결을 따라 묶고 재검토가 필요한 이유를 기록한다."""
    seen: set[tuple[str, str]] = set()
    remaining: set[str] = set()
    same: dict[str, set[str]] = defaultdict(set)
    different: dict[str, set[str]] = defaultdict(set)
    pending: set[str] = set()

    for row in rows:
        left, right = row.left, row.right
        for key in (left, right):
            if not isinstance(key, str) or not key or key != key.strip():
                raise ValueError("사례 ID가 비어 있거나 형식이 잘못되었습니다.")
        if left == right:
            raise ValueError("같은 사례 ID끼리 비교할 수 없습니다.")
        pair = (min(left, right), max(left, right))
        if pair in seen:
            raise ValueError(f"중복된 비교 쌍입니다. {pair}")
        seen.add(pair)
        remaining.update(pair)

        decision = pair_decision(row.a, row.b)
        if decision == "same":
            same[left].add(right)
            same[right].add(left)
        elif decision == "different":
            different[left].add(right)
        else:
            pending.update(pair)

    blocks = []
    while remaining:
        start = remaining.pop()
        members = {start}
        stack = [start]
        while stack:
            for neighbor in same[stack.pop()]:
                if neighbor in remaining:
                    remaining.remove(neighbor)
                    members.add(neighbor)
                    stack.append(neighbor)

        # 묶음이 완성된 뒤에만 내부 모순을 판단한다.
        reason: Reason
        if any(not different[key].isdisjoint(members) for key in members):
            reason = "conflict"
        elif not pending.isdisjoint(members):
            reason = "pending"
        elif len(members) > 1:
            reason = "same"
        else:
            continue
        blocks.append(Block(tuple(sorted(members)), reason))

    return tuple(sorted(blocks, key=lambda block: block.members))
