"""실습 44 · 5% 카나리의 추가 관측과 실험 재개 조건."""

from rule_replay.experiments.followup_inputs import (
    MIN_CANDIDATES,
    MIN_WINDOWS,
    Plan,
    Reading,
    Signal,
    Study,
)


def classify_window(reading: Reading) -> Signal:
    """오류율 차이와 p95 비율을 정수로 비교한다."""
    if not isinstance(reading, Reading):
        raise ValueError("Reading 입력이 필요합니다.")
    if reading.critical:
        return "critical"
    base, candidate = reading.baseline, reading.candidate
    if base is None or candidate is None:
        return "missing"

    # 각 집단의 오류율 차이가 2%p를 넘는지 공통 분모로 비교한다.
    gap = candidate.errors * base.count - base.errors * candidate.count
    errors = 100 * gap > 2 * base.count * candidate.count
    latency = 2 * candidate.p95_ns > 3 * base.p95_ns
    if errors and latency:
        return "both"
    if errors:
        return "errors"
    if latency:
        return "latency"
    return "steady"


def plan_followup(study: Study) -> Plan:
    """예산 안에서 관측을 순서대로 처리하고 최초 결정 시점에 멈춘다."""
    if not isinstance(study, Study):
        raise ValueError("Study 입력이 필요합니다.")

    windows = candidates = 0
    degraded = False
    extra = study.extra[: study.budget]
    for reading in study.history + extra:
        signal = classify_window(reading)
        if signal == "critical":
            return Plan("rollback", signal, reading.slot, 0, 0)
        if signal == "missing":
            windows = candidates = 0
            degraded = False
            continue

        windows += 1
        candidates += reading.candidate.count
        if signal != "steady":
            if degraded:
                return Plan("rollback", signal, reading.slot, windows, candidates)
            degraded = True
            continue

        degraded = False
        if windows >= MIN_WINDOWS and candidates >= MIN_CANDIDATES:
            action = "recheck" if study.goal == "normal" else "probe_gap"
            return Plan(action, signal, reading.slot, windows, candidates)

    action = "observe" if len(extra) < study.budget else "hold"
    return Plan(action, signal, reading.slot, windows, candidates)
