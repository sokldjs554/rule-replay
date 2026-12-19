"""실습 25 · 한 종류의 장애에 대한 탐지와 복구 시간을 검증한다."""

from dataclasses import dataclass
from typing import Annotated, Literal, Self

from pydantic import Field, StrictInt, model_validator

from rule_replay.models import Contract

Fault = Literal["crash", "disconnect", "timeout", "duplicate"]
FAULTS: tuple[Fault, ...] = ("crash", "disconnect", "timeout", "duplicate")
TRIALS = 30
TARGET_US = 120_000_000
Count = Annotated[StrictInt, Field(ge=0)]


class Observation(Contract):
    """One inspection, including unsuccessful or unconfirmed outcomes in exercises."""

    fault: Fault
    number: Annotated[StrictInt, Field(ge=1, le=TRIALS)]
    detected_us: Count
    checked_us: Count
    tickets: Count
    results: Count
    state: Literal["completed", "failed", "unknown"]

    @model_validator(mode="after")
    def ordered(self) -> Self:
        if self.checked_us < self.detected_us:
            raise ValueError("Inspection precedes detection")
        return self


@dataclass(frozen=True)
class RecoveryStats:
    trials: int
    verified: int
    duplicate_effects: int
    detection_p95_us: int
    recovery_p95_us: int | None
    after_detection_p95_us: int | None
    meets_target: bool | None


def summarize(rows: tuple[Observation, ...]) -> RecoveryStats:
    """한 종류의 장애만 받는다. 표본과 판정 기준은 README를 따른다."""
    if not rows:
        raise ValueError("장애 관측 기록이 없습니다.")

    seen: set[int] = set()
    detection: list[int] = []
    recovery: list[int] = []
    after_detection: list[int] = []
    duplicate_effects = 0

    for row in rows:
        if row.fault != rows[0].fault:
            raise ValueError("서로 다른 장애 유형이 섞여 있습니다.")
        if row.number in seen:
            raise ValueError(f"{row.number}회차가 중복되었습니다.")
        seen.add(row.number)

        detection.append(row.detected_us)
        duplicate_effects += max(0, row.tickets - 1)
        if row.state == "completed" and row.tickets == 1 and row.results == 1:
            recovery.append(row.checked_us)
            after_detection.append(row.checked_us - row.detected_us)

    def p95(values: list[int]) -> int:
        rank = (95 * len(values) + 99) // 100
        return sorted(values)[rank - 1]

    recovery_p95 = p95(recovery) if recovery else None
    meets_target = None
    if len(rows) == TRIALS:
        meets_target = (
            len(recovery) == TRIALS
            and duplicate_effects == 0
            and recovery_p95 is not None
            and recovery_p95 <= TARGET_US
        )

    return RecoveryStats(
        trials=len(rows),
        verified=len(recovery),
        duplicate_effects=duplicate_effects,
        detection_p95_us=p95(detection),
        recovery_p95_us=recovery_p95,
        after_detection_p95_us=p95(after_detection) if after_detection else None,
        meets_target=meets_target,
    )
