"""Practice 10. Complete find_leaks without changing the public types."""

from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True)
class Case:
    id: str
    split: Literal["dev", "calibration", "locked"]
    family: str
    text: str


def find_leaks(cases: list[Case]) -> list[tuple[str, ...]]:
    """Return every group connected across splits in deterministic order."""
    raise NotImplementedError("실습 10 · 데이터 분할 누출을 찾아 보세요.")
