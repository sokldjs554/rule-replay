"""Practice 07 · compare recorded runs without calling a provider."""

from dataclasses import dataclass
from typing import Literal

Factor = Literal["policy", "prompt", "retrieval", "model"]


@dataclass(frozen=True)
class Run:
    family: str
    case_id: str
    repeat: int
    success: bool
    cost_microusd: int
    latency_ms: int


@dataclass(frozen=True)
class Arm:
    mode: Literal["replay", "live"]
    policy: str
    prompt: str
    retrieval: str
    model: str
    runs: tuple[Run, ...]


@dataclass(frozen=True)
class Metrics:
    successes: int
    rate: float
    total_microusd: int
    per_success_microusd: float | None
    p95_ms: int


@dataclass(frozen=True)
class Comparison:
    factor: Factor
    pairs: int
    families: int
    baseline: Metrics
    candidate: Metrics
    delta: float
    ci95: tuple[float, float]


def compare(baseline: Arm, candidate: Arm, *, draws: int = 2000, seed: int = 42) -> Comparison:
    """Validate one factor and estimate paired differences. See README.md."""
    raise NotImplementedError("실습 07 · compare를 직접 구현해 주세요.")
