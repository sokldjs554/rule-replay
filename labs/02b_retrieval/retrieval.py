"""실습 02B · 여러 경로에서 수집한 검증 후보와 선정 근거를 합친다."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Literal

Source = Literal["clause", "keyword", "semantic", "required"]
SOURCE_ORDER: tuple[Source, ...] = ("clause", "keyword", "semantic", "required")


@dataclass(frozen=True)
class Match:
    case_id: str
    reasons: tuple[Source, ...]


def merge_hits(case_ids: Sequence[str], hits: Mapping[Source, Sequence[str]]) -> tuple[Match, ...]:
    """입력 순서, 중복, 오류 처리 요구사항은 README를 참고하세요."""
    reasons: dict[str, set[Source]] = {}
    for case_id in case_ids:
        if case_id in reasons:
            raise ValueError(f"중복된 원본 ID: {case_id}")
        reasons[case_id] = set()

    for source, ids in hits.items():
        if source not in SOURCE_ORDER:
            raise ValueError(f"알 수 없는 검색 경로: {source}")
        for case_id in ids:
            if case_id not in reasons:
                raise ValueError(f"원본에 없는 검색 결과 ID: {case_id}")
            reasons[case_id].add(source)

    return tuple(
        Match(case_id, tuple(source for source in SOURCE_ORDER if source in found))
        for case_id, found in reasons.items()
        if found
    )
