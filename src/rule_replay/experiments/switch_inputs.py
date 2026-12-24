"""Lab 62. Aligned observations, including failed predictions. No scoring here."""

from dataclasses import dataclass
from typing import Literal

from rule_replay.experiments.boundary_inputs import Pair, validate_pair

Stage = Literal["raw", "shadow", "final"]


@dataclass(frozen=True)
class Match:
    reference: Pair
    challenger: Pair


@dataclass(frozen=True)
class Table:
    both: int
    reference_only: int
    challenger_only: int
    neither: int
    reference_unsafe: int
    challenger_unsafe: int


@dataclass(frozen=True)
class SwitchAudit:
    raw: Table
    shadow: Table
    final: Table
    reference_retries: int
    challenger_retries: int
    by_shadow: int
    by_final: int
    gained: int
    lost: int
    missing: int
    decision: Literal["stop", "hold", "gain", "no_gain"]
    release_evidence: Literal[False] = False


def validate_matches(rows: tuple[Match, ...]) -> None:
    """A row represents two requests shared by the same two models."""
    if not isinstance(rows, tuple) or not rows:
        raise ValueError("비어 있지 않은 Match 튜플이 필요합니다.")
    margins = set()
    seen = set()
    for row in rows:
        if not isinstance(row, Match):
            raise ValueError("Match 형식을 확인하세요.")
        a, b = row.reference, row.challenger
        for pair in (a, b):
            validate_pair(pair)
            if pair.arm != "observed":
                raise ValueError("오류 주입군은 비교에서 제외합니다.")
        if a.margin != b.margin or a.margin in margins:
            raise ValueError("시간 간격이 다르거나 중복됐습니다.")
        margins.add(a.margin)
        for left, right in ((a.inside, b.inside), (a.outside, b.outside)):
            key = left.trace.binding
            if key != right.trace.binding or key in seen:
                raise ValueError("안팎의 요청 연결 키가 다르거나 중복됐습니다.")
            seen.add(key)
