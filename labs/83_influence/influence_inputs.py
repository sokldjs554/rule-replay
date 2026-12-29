"""실습 83의 공개 입출력 형식."""

from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True)
class Trial:
    id: str
    case_id: str
    previous_ok: bool
    versioned_ok: bool


@dataclass(frozen=True)
class Impact:
    omitted: str
    remaining: int
    gained: int
    lost: int


@dataclass(frozen=True)
class Stability:
    status: Literal["robust", "fragile", "no_gain", "insufficient"]
    rows: tuple[Impact, ...]
