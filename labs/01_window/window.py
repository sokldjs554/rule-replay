"""실습 01. 표준 라이브러리만 사용합니다. 아래 함수 본문만 작성하세요."""

from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True)
class Window:
    anchor: Literal["purchase", "receipt"]
    unit: Literal["calendar_day", "elapsed_hour"]
    limit: int
    inclusive: bool = True
    exclusions: frozenset[str] = frozenset()


@dataclass(frozen=True)
class Change:
    kind: Literal["expand", "shrink", "same", "review"]
    # 결과가 달라지는 첫 번째·마지막 정수 시점. 둘 다 포함.
    first: int | None = None
    last: int | None = None


def compare_windows(before: Window, after: Window) -> Change:
    """두 기간의 변경 방향과 영향을 받는 구간을 반환합니다. README 참조."""
    raise NotImplementedError("실습 01 — 직접 구현할 부분입니다")
