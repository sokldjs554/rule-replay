"""실습 16 · 기존 예약과 확정 청구를 반영해 다음 실험의 예산을 판단한다."""

from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True)
class Event:
    job: str
    kind: Literal["reserve", "settle"]
    amount: int  # microUSD


@dataclass(frozen=True)
class Budget:
    spent: int
    reserved: int
    available: int
    shortfall: int
    allowed: bool


def check_budget(limit: int, events: tuple[Event, ...], requested: int) -> Budget:
    """다음 실험 하나를 추가할 수 있는지 확인한다. 금액 단위와 계약은 README 참고."""
    raise NotImplementedError("실습 16 · check_budget을 작성하세요.")
