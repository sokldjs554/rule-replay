"""Practice 11. Measure two reviewers' original judgments before arbitration."""

from dataclasses import dataclass
from typing import Literal

Label = Literal["승인", "거절", "검토"]


@dataclass(frozen=True)
class Agreement:
    paired: int
    missing: int
    observed: float | None
    expected: float | None
    kappa: float | None
    disputes: tuple[str, ...]


def measure(left: dict[str, Label | None], right: dict[str, Label | None]) -> Agreement:
    """Compare the two ballots for one policy version, aligned by case ID."""
    raise NotImplementedError("실습 11 · 조정 전 검토자 일치도를 계산하세요.")
