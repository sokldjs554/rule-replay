"""실습 02 · 정책 변경에 따른 빠른 검증 대상 선정."""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from rule_replay.policy.window import Change


@dataclass(frozen=True)
class Candidate:
    case_id: str
    group: Literal["linked", "guard", "review", "outside"]
    day: int | None = None


@dataclass(frozen=True)
class Selection:
    review: tuple[str, ...] = ()
    direct: tuple[str, ...] = ()
    boundary: tuple[str, ...] = ()
    guard: tuple[str, ...] = ()


def select_cases(change: Change, candidates: Sequence[Candidate]) -> Selection:
    """한 조항의 달력 날짜 변경에 맞춰 검토·직접 영향·인접 경계·보호 사례를 고른다."""
    raise NotImplementedError("실습 02 — 직접 구현할 부분입니다")
