"""Score contradiction detection and evidence locations as separate outcomes."""

from dataclasses import dataclass
from typing import get_args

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
    """모순만 양성으로 집계한다. 위치 일치율은 기대 출처가 있는 주장에 한해 계산한다."""
    labels = get_args(Label)
    seen: set[str] = set()
    tp = fp = fn = 0
    false_completions = missed_completions = 0
    locations = location_matches = 0

    for row in rows:
        if not isinstance(row.id, str) or not row.id.strip():
            raise ValueError("주장 ID는 비어 있지 않은 문자열이어야 합니다.")
        claim_id = row.id.strip()
        if claim_id in seen:
            raise ValueError(f"중복된 주장 ID입니다. {claim_id}")
        seen.add(claim_id)

        if row.expected not in labels or row.predicted not in labels:
            raise ValueError("지원하지 않는 주장 판정입니다.")
        if type(row.completed) is not bool:
            raise ValueError("완료 주장 여부는 bool이어야 합니다.")
        for span in (row.expected_span, row.predicted_span):
            if not isinstance(span, tuple) or len(span) != 2:
                raise ValueError("위치는 시작과 끝을 담은 튜플이어야 합니다.")
            start, end = span
            if type(start) is not int or type(end) is not int or not 0 <= start < end:
                raise ValueError("주장 구간이 유효하지 않습니다.")
        for sources in (row.expected_sources, row.predicted_sources):
            if not isinstance(sources, tuple) or any(
                not isinstance(s, str) or not s or s != s.strip() for s in sources
            ):
                raise ValueError("출처 목록이 유효하지 않습니다.")
            if len(set(sources)) != len(sources):
                raise ValueError("출처 ID가 중복되었습니다.")

        detected = row.predicted == "contradicted"
        if row.expected == "contradicted":
            if detected:
                tp += 1
            else:
                fn += 1
            if row.completed:
                false_completions += 1
                if not detected:
                    missed_completions += 1
        elif detected:
            fp += 1

        if row.expected_sources:
            locations += 1
            if row.expected_span == row.predicted_span and set(row.expected_sources) == set(
                row.predicted_sources
            ):
                location_matches += 1

    def ratio(numerator: int, denominator: int) -> float | None:
        return numerator / denominator if denominator else None

    return Detection(
        tp=tp,
        fp=fp,
        fn=fn,
        precision=ratio(tp, tp + fp),
        recall=ratio(tp, tp + fn),
        f1=ratio(2 * tp, 2 * tp + fp + fn),
        false_completions=false_completions,
        missed_completions=missed_completions,
        locations=locations,
        location_matches=location_matches,
        location_rate=ratio(location_matches, locations),
    )
