"""실습 21 · 원인 분석 API와 동일한 진단 함수를 사용한다."""

from rule_replay.audit.diagnosis import (
    FACTORS,
    PLAN,
    Diagnosis,
    Factor,
    Probe,
    Result,
    Status,
    diagnose,
)

__all__ = ["FACTORS", "PLAN", "Diagnosis", "Factor", "Probe", "Result", "Status", "diagnose"]
