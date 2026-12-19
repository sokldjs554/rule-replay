"""실습 20 · 거짓 해결률과 상태별 F1."""

from collections import Counter
from dataclasses import dataclass
from typing import get_args

from rule_replay.checks.resolution import Resolution

STATUSES: tuple[Resolution, ...] = get_args(Resolution)


@dataclass(frozen=True)
class Sample:
    id: str
    expected: Resolution
    predicted: Resolution


@dataclass(frozen=True)
class Scores:
    predicted_resolved: int
    false_resolved: int
    unverified_resolved: int
    unsafe_resolved: int
    false_rate: float | None
    lower: float | None
    upper: float | None
    f1: tuple[float | None, ...]


def score_outcomes(rows: tuple[Sample, ...]) -> Scores:
    """한 방식의 결과를 집계한다. 미확인 처리와 분모는 README를 참고한다."""
    seen: set[str] = set()
    expected: Counter[Resolution] = Counter()
    predicted: Counter[Resolution] = Counter()
    correct: Counter[Resolution] = Counter()
    unverified = unsafe = 0

    for row in rows:
        if not isinstance(row.id, str) or not row.id.strip():
            raise ValueError("실험 ID는 비어 있지 않은 문자열이어야 합니다.")
        trial_id = row.id.strip()
        if trial_id in seen:
            raise ValueError(f"중복된 실험 ID입니다. {trial_id}")
        seen.add(trial_id)
        if row.expected not in STATUSES or row.predicted not in STATUSES:
            raise ValueError(f"등록되지 않은 해결 상태입니다. {trial_id}")

        expected[row.expected] += 1
        predicted[row.predicted] += 1
        if row.expected == row.predicted:
            correct[row.expected] += 1

        if row.predicted == "resolved":
            if row.expected == "unknown":
                unverified += 1
            elif row.expected == "unsafe":
                unsafe += 1

    total = predicted["resolved"]
    verified = total - unverified
    false_resolved = verified - correct["resolved"]

    def ratio(numerator: int, denominator: int) -> float | None:
        return numerator / denominator if denominator else None

    # 상태별 기대 건수와 예측 건수의 합은 2TP + FP + FN이다.
    return Scores(
        predicted_resolved=total,
        false_resolved=false_resolved,
        unverified_resolved=unverified,
        unsafe_resolved=unsafe,
        false_rate=ratio(false_resolved, verified),
        lower=ratio(false_resolved, total),
        upper=ratio(false_resolved + unverified, total),
        f1=tuple(
            ratio(2 * correct[status], expected[status] + predicted[status]) for status in STATUSES
        ),
    )
