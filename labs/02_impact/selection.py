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
    seen: set[str] = set()
    review: list[str] = []
    direct: list[str] = []
    boundary: list[str] = []
    guard: list[str] = []

    for case in candidates:
        case_id = case.case_id
        if case_id in seen:
            raise ValueError(f"중복된 사례 ID: {case_id}")
        seen.add(case_id)

        if case.group == "outside":
            continue
        if case.group == "guard":
            guard.append(case_id)
        elif case.group == "review" or case.day is None or change.kind == "review":
            review.append(case_id)
        elif change.kind != "same":
            first, last = change.first, change.last
            assert first is not None and last is not None
            if first <= case.day <= last:
                direct.append(case_id)
            elif case.day == first - 1 or case.day == last + 1:
                boundary.append(case_id)

    return Selection(
        review=tuple(review),
        direct=tuple(direct),
        boundary=tuple(boundary),
        guard=tuple(guard),
    )
