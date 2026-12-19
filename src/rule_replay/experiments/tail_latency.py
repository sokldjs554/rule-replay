"""실습 23 · 평가 접수와 완료 확인의 지연 시간 분리."""

from dataclasses import dataclass

SUBMIT_P95_US = 300_000
SUBMIT_P99_US = 800_000


@dataclass(frozen=True, slots=True)
class Sample:
    round: int
    sequence: int
    submit_us: int
    status_us: int
    completion_us: int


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
    if any(type(n) is not int or n <= 0 for n in (rounds, per_round)):
        raise ValueError("회차 수와 회차별 표본 수는 양의 정수여야 합니다.")
    if len(samples) != rounds * per_round:
        raise ValueError("전체 표본 수가 측정 계획과 다릅니다.")

    groups: list[dict[int, Sample]] = [{} for _ in range(rounds)]
    for sample in samples:
        if type(sample.round) is not int or not 1 <= sample.round <= rounds:
            raise ValueError("회차 번호가 유효하지 않습니다.")
        if type(sample.sequence) is not int or not 1 <= sample.sequence <= per_round:
            raise ValueError("회차 내 순번이 유효하지 않습니다.")
        group = groups[sample.round - 1]
        if sample.sequence in group:
            raise ValueError(f"{sample.round}회차 {sample.sequence}번 표본이 중복되었습니다.")
        times = (sample.submit_us, sample.status_us, sample.completion_us)
        if any(type(t) is not int or t < 0 for t in times):
            raise ValueError("측정 시간은 0 이상의 정수여야 합니다.")
        if sample.completion_us < sample.submit_us + sample.status_us:
            raise ValueError("완료 확인 시간이 접수와 조회 시간의 합보다 짧습니다.")
        group[sample.sequence] = sample

    def latency(values: list[int]) -> Latency:
        values.sort()

        def percentile(p: int) -> int:
            rank = (p * len(values) + 99) // 100
            return values[rank - 1]

        return Latency(percentile(50), percentile(95), percentile(99))

    results = []
    for round_id, group in enumerate(groups, start=1):
        submit = latency([s.submit_us for s in group.values()])
        results.append(
            RoundStats(
                round_id=round_id,
                submit=submit,
                status=latency([s.status_us for s in group.values()]),
                completion=latency([s.completion_us for s in group.values()]),
                meets_target=submit.p95_us <= SUBMIT_P95_US and submit.p99_us <= SUBMIT_P99_US,
            )
        )
    return tuple(results)
