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


EXAMPLES = (
    Failure(1, 429, 7),
    Failure(3, 503),
    Failure(4, 429, 2),
    Failure(1, 403),
    Failure(1, None),
    Failure(1, 200),
)
