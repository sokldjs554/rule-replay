"""실습 24 · 고정 시간 동안 완료한 작업과 워커 대기열을 집계한다."""

from collections import Counter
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
    if any(type(n) is not int or n <= 0 for n in (clients, window_us)):
        raise ValueError("클라이언트 수와 측정 시간은 양의 정수여야 합니다.")
    if not rows:
        raise ValueError("측정 기록이 없습니다.")

    seen: set[tuple[int, int]] = set()
    changes: Counter[int] = Counter()
    accepted = completed = throttled = server_errors = transport_errors = 0
    for row in rows:
        if row.client > clients or row.start_us >= window_us:
            raise ValueError("클라이언트 번호 또는 요청 시작 시각이 측정 범위를 벗어났습니다.")
        key = (row.client, row.sequence)
        if key in seen:
            raise ValueError(f"중복된 요청입니다. {key}")
        seen.add(key)

        if row.status == 202:
            accepted += 1
            if row.finish_us < window_us:
                completed += 1

            end = min(row.worker_us, window_us)
            if row.response_us < end:
                changes[row.response_us] += 1
                changes[end] -= 1
        elif row.status == 429:
            throttled += 1
        elif row.status == 0:
            transport_errors += 1
        else:
            server_errors += 1

    # 같은 시각의 대기 시작과 종료를 모두 반영한 뒤 최초 최대값만 기록한다.
    waiting = peak_waiting = 0
    first_peak_us = None
    for instant, change in sorted(changes.items()):
        waiting += change
        if waiting > peak_waiting:
            peak_waiting = waiting
            first_peak_us = instant

    attempts = len(rows)
    responses = attempts - transport_errors
    meets_target = None
    if clients == 20 and responses:
        meets_target = server_errors * 100 < responses

    return LoadStats(
        attempts=attempts,
        accepted=accepted,
        completed=completed,
        drained=accepted - completed,
        throttled=throttled,
        server_errors=server_errors,
        transport_errors=transport_errors,
        completed_rps=completed * 1_000_000 / window_us,
        error_rate=(throttled + server_errors + transport_errors) / attempts,
        server_error_rate=server_errors / responses if responses else None,
        peak_waiting=peak_waiting,
        first_peak_us=first_peak_us,
        meets_target=meets_target,
    )
