"""실습 21 · 정답을 가린 교체 실험에서 원인 후보 찾기."""

from dataclasses import dataclass
from typing import Literal

from rule_replay.audit.causes import FACTORS as FACTORS
from rule_replay.audit.causes import PLAN as PLAN
from rule_replay.audit.causes import Factor, Result

Status = Literal["healthy", "single", "joint", "ambiguous", "unknown", "inconsistent"]


@dataclass(frozen=True)
class Probe:
    fixed: tuple[Factor, ...]
    result: Result


@dataclass(frozen=True)
class Diagnosis:
    status: Status
    candidates: tuple[tuple[Factor, ...], ...] = ()


def diagnose(probes: tuple[Probe, ...]) -> Diagnosis:
    """README의 검증 순서와 최소 교체 집합 규칙에 따라 후보를 반환한다."""
    raise NotImplementedError("labs/21_diagnosis/diagnosis.py의 diagnose를 작성해 주세요.")
