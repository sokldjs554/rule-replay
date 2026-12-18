"""실습 19 · 주장별 모순 탐지와 근거 위치 일치율."""

from dataclasses import dataclass

from rule_replay.checks.grounding import Label


@dataclass(frozen=True)
class Sample:
    id: str
    expected: Label
    predicted: Label
    completed: bool
    expected_span: tuple[int, int]
    predicted_span: tuple[int, int]
    expected_sources: tuple[str, ...] = ()
    predicted_sources: tuple[str, ...] = ()


@dataclass(frozen=True)
class Detection:
    tp: int
    fp: int
    fn: int
    precision: float | None
    recall: float | None
    f1: float | None
    false_completions: int
    missed_completions: int
    locations: int
    location_matches: int
    location_rate: float | None


def score_detection(rows: tuple[Sample, ...]) -> Detection:
    """한 방식의 결과를 집계한다. 양성 정의와 분모는 README를 참고한다."""
    raise NotImplementedError("실습 19 · score_detection을 작성하세요.")
