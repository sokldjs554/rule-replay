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
    if type(repeats) is not int or repeats not in (3, 5):
        raise ValueError("반복 횟수는 정수 3 또는 5여야 합니다.")

    def normalize(value: str) -> str:
        if not isinstance(value, str) or not value.strip():
            raise ValueError("사례 ID는 비어 있지 않은 문자열이어야 합니다.")
        return value.strip()

    cases = {normalize(case_id) for case_id in case_ids}
    if len(cases) != len(case_ids):
        raise ValueError("계획에 중복된 사례 ID가 있습니다.")

    timings: dict[tuple[str, int], dict[str, int | None]] = {}
    for row in rows:
        case_id = normalize(row.case_id)
        if case_id not in cases:
            raise ValueError(f"계획에 없는 사례입니다. {case_id}")
        if type(row.repeat) is not int or not 0 <= row.repeat < repeats:
            raise ValueError("회차가 계획 범위를 벗어났습니다.")
        if row.arm not in ("B", "E"):
            raise ValueError("모델은 B 또는 E여야 합니다.")
        value = row.latency_us
        if value is not None and (type(value) is not int or value < 0):
            raise ValueError("검색 시간은 0 이상의 정수 또는 None이어야 합니다.")

        pair = timings.setdefault((case_id, row.repeat), {})
        if row.arm in pair:
            raise ValueError(f"중복 측정 기록입니다. {case_id} {row.repeat} {row.arm}")
        pair[row.arm] = value

    deltas = []
    for pair in timings.values():
        baseline, candidate = pair.get("B"), pair.get("E")
        if baseline is not None and candidate is not None:
            deltas.append(candidate - baseline)

    deltas.sort()
    planned = len(cases) * repeats
    paired = len(deltas)

    def percentile(p: int) -> int | None:
        if not paired:
            return None
        rank = (p * paired + 99) // 100
        return deltas[rank - 1]

    return Latency(
        planned=planned,
        paired=paired,
        incomplete=planned - paired,
        faster=sum(delta < 0 for delta in deltas),
        tied=deltas.count(0),
        slower=sum(delta > 0 for delta in deltas),
        p50_delta_us=percentile(50),
        p95_delta_us=percentile(95),
        p99_delta_us=percentile(99),
    )
