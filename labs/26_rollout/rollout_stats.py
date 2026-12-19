"""실습 26 · 전환 요청과 두 대화의 실제 제공 버전을 대조한다."""

from dataclasses import dataclass
from typing import Literal

from rule_replay.experiments.rollout import ROUNDS, SCENARIOS, Observation, Route

Verdict = Literal["pass", "unsafe", "incomplete"]
__all__ = [
    "ROUNDS",
    "SCENARIOS",
    "Observation",
    "Route",
    "Verdict",
    "RolloutStats",
    "assess",
    "summarize",
]


@dataclass(frozen=True)
class RolloutStats:
    trials: int
    passed: int
    unsafe: int
    incomplete: int
    normal_rate: float | None
    restore_rate: float | None
    meets_target: bool | None


def assess(row: Observation) -> Verdict:
    """시나리오별 판정 기준과 우선순위는 README를 따른다."""
    raise NotImplementedError("한 회차의 전환과 제공 버전을 판정해 주세요.")


def summarize(rows: tuple[Observation, ...]) -> RolloutStats:
    """부분 표본과 완전한 실험의 판정을 구분한다."""
    raise NotImplementedError("시나리오별 분모와 중대 오통과 건수를 검증해 주세요.")
