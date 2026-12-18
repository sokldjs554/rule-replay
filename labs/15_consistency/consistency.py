"""실습 15 · 반복 실행의 전체 통과율과 정책 판정 전환율."""

from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True)
class Trial:
    case_id: str
    repeat: int
    decision: Literal["승인", "거절", "검토"] | None
    status: Literal["pass", "fail", "unknown"]


@dataclass(frozen=True)
class Consistency:
    cases: int
    all_pass: int
    failed: int
    incomplete: int
    pass_k: float | None
    comparable: int
    flips: int
    flip_rate: float | None


def analyze_consistency(
    case_ids: tuple[str, ...], trials: tuple[Trial, ...], k: int
) -> Consistency:
    """예정된 사례와 실제 반복 기록을 대조한다. 세부 기준은 README를 참고한다."""
    raise NotImplementedError("실습 15 · 함수 본문을 작성하세요.")
