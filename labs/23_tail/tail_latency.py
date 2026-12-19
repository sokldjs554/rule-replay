"""실습 23 · 평가 접수와 완료 확인의 지연 시간 분리."""

from dataclasses import dataclass

from rule_replay.experiments.api_timing import Sample


@dataclass(frozen=True)
class Latency:
    p50_us: int
    p95_us: int
    p99_us: int


@dataclass(frozen=True)
class RoundStats:
    round_id: int
    submit: Latency
    status: Latency
    completion: Latency
    meets_target: bool


def summarize(
    samples: tuple[Sample, ...], *, rounds: int, per_round: int
) -> tuple[RoundStats, ...]:
    """회차별 세 구간의 백분위수와 평가 접수 목표 충족 여부를 반환한다."""
    raise NotImplementedError("labs/23_tail/tail_latency.py의 summarize를 작성해 주세요.")
