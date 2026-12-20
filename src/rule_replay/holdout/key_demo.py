"""Fixed fictional votes shared by the public API and lab CLI."""

from typing import Literal

from rule_replay.holdout.answer_key import audit_labels, build_key
from rule_replay.holdout.trace_key import Cell, Issue, Ruling, Votes
from rule_replay.models import Contract

ROWS = (
    Votes("T2", "trip", "unknown", "unknown"),
    Votes("C1", "uses", (4,), (), (3, 4, 7)),
    Votes("T1", "trip", "pending", None),
    Votes("C1", "erasure", "verified", "verified"),
)
RULINGS = (
    Ruling("T1", "trip", "pending", "원장은 맞지만 취소 확인 알림이 없음"),
    Ruling("C1", "uses", (4,), "철회한 목적의 이전 버전으로 4번에서 조회함"),
)


class Demo(Contract):
    scope: Literal["public-exercise"] = "public-exercise"
    release_evidence: Literal[False] = False
    rows: tuple[Votes, ...] = ROWS
    issues: tuple[Issue, ...]
    rulings: tuple[Ruling, ...]
    cells: tuple[Cell, ...]


def demo(resolve: bool = False) -> Demo:
    return Demo(
        issues=audit_labels(ROWS),
        rulings=RULINGS if resolve else (),
        cells=build_key(ROWS, RULINGS) if resolve else (),
    )
