"""실습 27 · 채점기 변이 검출과 근거 없는 통과를 구분한다."""

from dataclasses import dataclass
from typing import Literal

from rule_replay.audit.reliability import METHODS, MODES, Grade, Method, Mode, Verdict

IDS = tuple(f"G{i:02}" for i in range(1, 11))
Human = Literal["pass", "block", "hold"]
__all__ = [
    "METHODS",
    "MODES",
    "IDS",
    "Grade",
    "Sample",
    "ReliabilityStats",
    "detected",
    "summarize",
]


@dataclass(frozen=True)
class Sample:
    id: str
    method: Method
    mode: Mode
    ledger_known: bool
    control: Verdict
    grade: Grade
    human: Human | None = None


@dataclass(frozen=True)
class ReliabilityStats:
    trials: int
    mutations: int
    detected: int
    unsupported: int
    detection_rate: float | None
    abstention_rate: float
    human_pairs: int
    human_agreement: float | None
    meets_target: bool | None


def detected(row: Sample) -> bool | None:
    """안내서의 변이별 신호와 실제 처리 결과를 함께 확인한다."""
    raise NotImplementedError("변이 검출 여부를 작성해 주세요.")


def summarize(rows: tuple[Sample, ...]) -> ReliabilityStats:
    """같은 채점기의 회차를 검증하고 지표별 분모를 분리한다."""
    raise NotImplementedError("채점기별 신뢰성 지표를 작성해 주세요.")
