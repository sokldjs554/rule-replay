"""실습 05 · 정규화된 주장 한 건을 실행 시점에 확보한 근거와 대조한다."""

from dataclasses import dataclass
from typing import Literal

Label = Literal["supported", "contradicted", "insufficient", "unknown", "non_factual"]
Unit = Literal["calendar_day", "elapsed_hour"]
Action = Literal["ticket", "refund"]


@dataclass(frozen=True)
class Claim:
    kind: Literal["limit", "completed", "ambiguous", "courtesy"]
    limit: int | None = None
    unit: Unit | None = None
    citation: str | None = None
    action: Action | None = None


@dataclass(frozen=True)
class Rule:
    source_id: str
    limit: int
    unit: Unit


@dataclass(frozen=True)
class Receipt:
    source_id: str
    order_id: str
    action: Action
    committed: bool
    recorded_at: int


@dataclass(frozen=True)
class Evidence:
    order_id: str
    as_of: int
    rule: Rule | None = None
    retrieved: tuple[str, ...] | None = None
    receipts: tuple[Receipt, ...] | None = None
    effects: tuple[Action, ...] | None = None


@dataclass(frozen=True)
class Finding:
    label: Label
    source_ids: tuple[str, ...] = ()


def check_claim(claim: Claim, evidence: Evidence) -> Finding:
    """실습 README의 판정 기준과 근거 ID 계약을 적용하세요."""
    raise NotImplementedError("실습 05 · check_claim을 작성하세요.")
