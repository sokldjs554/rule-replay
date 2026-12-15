"""Practice 07 · compare recorded runs without calling a provider."""

import random
from collections import Counter
from dataclasses import dataclass
from typing import Literal, get_args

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


def _index(runs: tuple[Run, ...]) -> dict[tuple[str, str, int], bool]:
    if not runs:
        raise ValueError("실행 기록이 비어 있습니다.")
    outcomes = {}
    for run in runs:
        if min(run.repeat, run.cost_microusd, run.latency_ms) < 0:
            raise ValueError("반복 번호, 비용, 지연 시간은 음수일 수 없습니다.")
        key = (run.family, run.case_id, run.repeat)
        if key in outcomes:
            raise ValueError("중복된 실행 기록입니다.")
        outcomes[key] = run.success
    return outcomes


def _metrics(runs: tuple[Run, ...]) -> Metrics:
    successes = sum(run.success for run in runs)
    total = sum(run.cost_microusd for run in runs)
    latencies = sorted(run.latency_ms for run in runs)
    return Metrics(
        successes=successes,
        rate=successes / len(runs),
        total_microusd=total,
        per_success_microusd=total / successes if successes else None,
        p95_ms=latencies[(95 * len(runs) - 1) // 100],
    )


def compare(baseline: Arm, candidate: Arm, *, draws: int = 2000, seed: int = 42) -> Comparison:
    """Validate one factor and estimate paired differences. See README.md."""
    if draws < 1:
        raise ValueError("추출 횟수는 1 이상이어야 합니다.")
    if baseline.mode != candidate.mode:
        raise ValueError("실행 모드가 다릅니다.")
    changed = [
        name for name in get_args(Factor) if getattr(baseline, name) != getattr(candidate, name)
    ]
    if len(changed) != 1:
        raise ValueError("비교 요인은 정확히 하나만 달라야 합니다.")

    before = _index(baseline.runs)
    after = _index(candidate.runs)
    if before.keys() != after.keys():
        raise ValueError("양쪽 실행 기록의 키가 일치하지 않습니다.")

    # 같은 키끼리 짝지어 가족별 실행 수와 성공 건수 차이를 미리 집계한다.
    sizes: Counter[str] = Counter()
    gains: Counter[str] = Counter()
    for key, success in before.items():
        family = key[0]
        sizes[family] += 1
        gains[family] += after[key] - success

    families = sorted(sizes)
    rng = random.Random(seed)
    deltas = []
    for _ in range(draws):
        sample = rng.choices(families, k=len(families))
        count = sum(sizes[name] for name in sample)
        deltas.append(sum(gains[name] for name in sample) / count)
    deltas.sort()

    base = _metrics(baseline.runs)
    trial = _metrics(candidate.runs)
    # 2.5%와 97.5%의 1부터 시작하는 순위를 배열 인덱스로 변환한다.
    return Comparison(
        factor=changed[0],
        pairs=len(before),
        families=len(families),
        baseline=base,
        candidate=trial,
        delta=trial.rate - base.rate,
        ci95=(deltas[(draws - 1) // 40], deltas[(39 * draws - 1) // 40]),
    )
