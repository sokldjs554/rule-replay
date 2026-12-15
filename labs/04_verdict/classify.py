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
    raise NotImplementedError("실습 04 · classify를 작성하세요.")
