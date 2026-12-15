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
    raise NotImplementedError("실습 02B · merge_hits를 작성하세요.")
