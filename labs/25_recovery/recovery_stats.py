"""실습 25 · 한 종류의 장애에 대한 탐지와 복구 시간을 검증한다."""

from dataclasses import dataclass

from rule_replay.experiments.recovery import TARGET_US, TRIALS, Observation

__all__ = ["Observation", "RecoveryStats", "TARGET_US", "TRIALS", "summarize"]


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
    raise NotImplementedError("labs/25_recovery/recovery_stats.py의 summarize를 작성해 주세요.")
