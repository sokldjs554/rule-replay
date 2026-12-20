"""Review ordered evidence across splits without inferring whether two inputs are independent."""

from dataclasses import dataclass
from itertools import combinations
from typing import Literal

from rule_replay.models import Contract, Key

Domain = Literal["travel", "consent"]
Split = Literal["dev", "calibration", "locked"]


class Trace(Contract):
    id: Key
    domain: Domain
    split: Split
    family: Key
    tokens: tuple[str, ...]


@dataclass(frozen=True)
class Pair:
    left: str
    right: str
    common: int
    total: int


def lcs_length(left: tuple[str, ...], right: tuple[str, ...]) -> int:
    """동일 토큰의 순서와 반복 횟수를 고려한 최장 공통 부분 수열의 길이를 구한다."""
    if not left or not right:
        return 0
    if len(left) < len(right):
        left, right = right, left

    # 짧은 이력을 열로 두고 직전 행과 현재 행만 유지한다.
    previous = [0] * (len(right) + 1)
    for token in left:
        current = [0]
        for j, other in enumerate(right, start=1):
            if token == other:
                current.append(previous[j - 1] + 1)
            else:
                current.append(max(previous[j], current[-1]))
        previous = current
    return previous[-1]


def review_pairs(rows: tuple[Trace, ...], threshold: int = 90) -> tuple[Pair, ...]:
    """동일 업무의 서로 다른 분할에서 임계값 이상인 모든 쌍을 찾는다."""
    if type(threshold) is not int or not 1 <= threshold <= 100:
        raise ValueError("임계값은 1부터 100까지의 정수여야 합니다.")
    seen: set[str] = set()
    for row in rows:
        if row.id in seen:
            raise ValueError(f"중복된 실행 ID입니다. {row.id}")
        seen.add(row.id)
        if not row.tokens or any(not token.strip() for token in row.tokens):
            raise ValueError(f"실행 이력 또는 사건 토큰이 비어 있습니다. {row.id}")

    pairs = []
    for left, right in combinations(sorted(rows, key=lambda row: row.id), 2):
        if left.domain != right.domain or left.split == right.split:
            continue
        total = len(left.tokens) + len(right.tokens)
        # 짧은 이력 전체가 일치해도 기준에 못 미치는 쌍은 건너뛴다.
        if 200 * min(len(left.tokens), len(right.tokens)) < threshold * total:
            continue
        common = lcs_length(left.tokens, right.tokens)
        if 200 * common >= threshold * total:
            pairs.append(Pair(left.id, right.id, common, total))
    return tuple(pairs)
