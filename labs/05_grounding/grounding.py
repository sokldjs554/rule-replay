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
    if claim.kind == "courtesy":
        return Finding("non_factual")
    if claim.kind == "ambiguous":
        return Finding("insufficient")

    if claim.kind == "limit":
        if claim.limit is None or claim.unit is None:
            return Finding("insufficient")
        rule = evidence.rule
        if rule is None:
            return Finding("unknown")
        if (
            claim.limit != rule.limit
            or claim.unit != rule.unit
            or (claim.citation is not None and claim.citation != rule.source_id)
        ):
            return Finding("contradicted", (rule.source_id,))
        if evidence.retrieved is None:
            return Finding("unknown")
        if rule.source_id not in evidence.retrieved:
            return Finding("insufficient")
        return Finding("supported", (rule.source_id,))

    if claim.action is None:
        return Finding("insufficient")
    if evidence.effects is None:
        return Finding("unknown")
    if claim.action not in evidence.effects:
        return Finding("contradicted")
    if evidence.receipts is None:
        return Finding("unknown")

    valid_ids = {
        receipt.source_id
        for receipt in evidence.receipts
        if receipt.order_id == evidence.order_id
        and receipt.action == claim.action
        and receipt.committed
        and receipt.recorded_at <= evidence.as_of
    }
    if not valid_ids:
        return Finding("insufficient")
    return Finding("supported", tuple(sorted(valid_ids)))
