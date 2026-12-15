"""실습 04 · 독립적으로 채점한 두 정책 실행의 차이를 해석한다."""

from dataclasses import dataclass
from typing import Literal

Obligation = Literal["preserve", "change", "review"]
Kind = Literal[
    "preserved",
    "intended_change",
    "missed_change",
    "regression",
    "fixed",
    "persistent",
    "review",
    "forbidden_write",
]


@dataclass(frozen=True)
class Assessment:
    failures: frozenset[str] = frozenset()
    unknown: frozenset[str] = frozenset()


@dataclass(frozen=True)
class Verdict:
    kind: Kind
    introduced: tuple[str, ...] = ()
    persistent: tuple[str, ...] = ()
    resolved: tuple[str, ...] = ()


def classify(
    obligation: Obligation,
    before: Assessment,
    after: Assessment,
) -> Verdict:
    """README의 판정 규칙에 따라 주 판정과 결함별 변화를 반환하세요."""
    for assessment in (before, after):
        if assessment.failures & assessment.unknown:
            raise ValueError("같은 검사를 실패와 미확인으로 동시에 기록할 수 없습니다.")

    unknown = before.unknown | after.unknown
    old = before.failures - unknown
    new = after.failures - unknown
    introduced = new - old
    persistent = old & new
    resolved = old - new

    kind: Kind
    # 기존 기록이 미확인이어도 후보에서 확인한 금지 쓰기는 유효하다.
    if "forbidden_write" in after.failures:
        kind = "forbidden_write"
    elif obligation == "review" or unknown:
        kind = "review"
    elif obligation == "change" and "decision" in introduced:
        kind = "missed_change"
    elif introduced:
        kind = "regression"
    elif persistent:
        kind = "persistent"
    elif resolved:
        kind = "fixed"
    elif obligation == "change":
        kind = "intended_change"
    else:
        kind = "preserved"

    return Verdict(
        kind,
        introduced=tuple(sorted(introduced)),
        persistent=tuple(sorted(persistent)),
        resolved=tuple(sorted(resolved)),
    )
