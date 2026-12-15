"""Integer window comparison contributed in practice/window-01."""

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
    if before.limit <= 0 or after.limit <= 0:
        raise ValueError("기한은 양수여야 합니다.")

    if (
        before.anchor != after.anchor
        or before.unit != after.unit
        or before.exclusions != after.exclusions
    ):
        return Change("review")

    before_last = before.limit if before.inclusive else before.limit - 1
    after_last = after.limit if after.inclusive else after.limit - 1

    if before_last < after_last:
        return Change("expand", before_last + 1, after_last)
    if before_last > after_last:
        return Change("shrink", after_last + 1, before_last)
    return Change("same")
