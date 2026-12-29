"""실습 82 · 응답을 확인하지 못한 알림과 다음 조치."""

from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True)
class Failure:
    attempt: int
    status: int | None
    retry_after: int | None = None


@dataclass(frozen=True)
class Plan:
    action: Literal["retry", "stop", "review"]
    delay: int | None = None
