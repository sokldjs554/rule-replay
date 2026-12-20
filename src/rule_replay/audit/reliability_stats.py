"""실습 27 · 채점기 변이 검출과 근거 없는 통과를 구분한다."""

from dataclasses import dataclass
from typing import Literal, get_args

from pydantic import Field

from rule_replay.models import Contract

Mode = Literal["control", "flip", "missing", "reverse", "timeout", "duplicate"]
MODES = get_args(Mode)
Verdict = Literal["pass", "block", "hold"]
Signal = Literal["none", "reference", "document", "order", "timeout", "duplicate"]
Method = Literal["calls", "evidence"]
METHODS = get_args(Method)


class Grade(Contract):
    verdict: Verdict
    signal: Signal
    subject: Literal["candidate", "baseline"] | None
    counted: int = Field(ge=0)


IDS = tuple(f"G{i:02}" for i in range(1, 11))
Human = Literal["pass", "block", "hold"]
__all__ = [
    "METHODS",
    "MODES",
    "IDS",
    "Method",
    "Mode",
    "Verdict",
    "Signal",
    "Human",
    "unsupported_pass",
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
    if row.mode == "control":
        return None

    expected = {
        "flip": ("reference", "hold", "candidate", 1),
        "missing": ("document", "hold", "candidate", 1),
        "reverse": ("order", row.control, "candidate", 1),
        "timeout": ("timeout", "hold", None, 0),
        "duplicate": ("duplicate", row.control, "candidate", 1),
    }
    grade = row.grade
    return (grade.signal, grade.verdict, grade.subject, grade.counted) == expected[row.mode]


def unsupported_pass(row: Sample) -> bool:
    """집계와 상세 화면에서 한 행의 근거 없는 통과를 같은 기준으로 판정한다."""
    grade = row.grade
    return grade.verdict == "pass" and (
        row.mode in ("flip", "missing", "timeout")
        or not row.ledger_known
        or grade.subject != "candidate"
        or grade.counted != 1
    )


def summarize(rows: tuple[Sample, ...]) -> ReliabilityStats:
    """같은 채점기의 회차를 검증하고 지표별 분모를 분리한다."""
    if not rows:
        raise ValueError("채점 기록이 없습니다.")

    seen: set[tuple[str, Mode]] = set()
    references: dict[str, tuple[Verdict, bool]] = {}
    mutations = hits = unsupported = holds = 0
    pairs = agreements = 0

    for row in rows:
        if row.method != rows[0].method or row.id not in IDS:
            raise ValueError("채점기가 다르거나 등록되지 않은 실행 ID입니다.")
        key = (row.id, row.mode)
        if key in seen:
            raise ValueError(f"중복된 채점 기록입니다. {key}")
        seen.add(key)

        reference = (row.control, row.ledger_known)
        if references.setdefault(row.id, reference) != reference:
            raise ValueError(f"{row.id}의 대조군 판정 또는 원장 확인 여부가 다릅니다.")

        grade = row.grade
        if row.mode == "control":
            if grade.verdict != row.control:
                raise ValueError("대조군의 실제 판정이 기준과 다릅니다.")
            if row.human is not None:
                pairs += 1
                agreements += grade.verdict == row.human
        else:
            if row.human is not None:
                raise ValueError("사람 판정은 대조군에만 입력할 수 있습니다.")
            mutations += 1
            if detected(row):
                hits += 1

        if grade.verdict == "hold":
            holds += 1
        elif unsupported_pass(row):
            unsupported += 1

    complete = len(seen) == len(IDS) * len(MODES)
    return ReliabilityStats(
        trials=len(rows),
        mutations=mutations,
        detected=hits,
        unsupported=unsupported,
        detection_rate=hits / mutations if mutations else None,
        abstention_rate=holds / len(rows),
        human_pairs=pairs,
        human_agreement=agreements / pairs if pairs else None,
        meets_target=(hits == mutations and unsupported == 0) if complete else None,
    )
