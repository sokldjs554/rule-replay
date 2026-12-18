"""실습 17 · 같은 사례와 회차의 검색 지연 차이를 분석한다."""

from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True)
class Timing:
    case_id: str
    repeat: int
    arm: Literal["B", "E"]
    latency_us: int | None


@dataclass(frozen=True)
class Latency:
    planned: int
    paired: int
    incomplete: int
    faster: int
    tied: int
    slower: int
    p50_delta_us: int | None
    p95_delta_us: int | None
    p99_delta_us: int | None


def compare_latency(case_ids: tuple[str, ...], rows: tuple[Timing, ...], repeats: int) -> Latency:
    """B와 E의 기록을 짝지어 E − B를 마이크로초 단위로 집계한다. README 참고."""
    raise NotImplementedError("실습 17 · compare_latency를 작성하세요.")
