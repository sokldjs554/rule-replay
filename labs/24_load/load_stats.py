"""실습 24 · 고정 시간 동안 완료한 작업과 워커 대기열을 집계한다."""

from dataclasses import dataclass

from rule_replay.experiments.load_capture import Attempt


@dataclass(frozen=True)
class LoadStats:
    attempts: int
    accepted: int
    completed: int
    drained: int
    throttled: int
    server_errors: int
    transport_errors: int
    completed_rps: float
    error_rate: float
    server_error_rate: float | None
    peak_waiting: int
    first_peak_us: int | None
    meets_target: bool | None


def summarize(rows: tuple[Attempt, ...], *, clients: int, window_us: int) -> LoadStats:
    """동시 부하 한 단계의 결과를 반환한다. 시간 경계와 분모는 README를 따른다."""
    raise NotImplementedError("labs/24_load/load_stats.py의 summarize를 작성해 주세요.")
