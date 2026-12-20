"""실습 32 · 입력과 반환 형식을 유지하고 두 함수를 작성한다."""

from dataclasses import dataclass

from rule_replay.holdout.traces import Trace


@dataclass(frozen=True)
class Pair:
    left: str
    right: str
    common: int
    total: int


def lcs_length(left: tuple[str, ...], right: tuple[str, ...]) -> int:
    """동일 토큰의 순서와 반복 횟수를 고려한 최장 공통 부분 수열의 길이를 구한다."""
    raise NotImplementedError("실습 32 · lcs_length")


def review_pairs(rows: tuple[Trace, ...], threshold: int = 90) -> tuple[Pair, ...]:
    """동일 업무의 서로 다른 분할에서 임계값 이상인 모든 쌍을 찾는다."""
    raise NotImplementedError("실습 32 · review_pairs")
