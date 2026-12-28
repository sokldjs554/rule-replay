"""Lab 78. Bind a lost switch request to its own attempt and expected revision."""

from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from typing import Literal

from rule_replay.experiments.handoff_closure_inputs import validate_incident
from rule_replay.experiments.handoff_promotion_inputs import (
    Change,
    Route,
    validate_change,
    validate_route,
)
from rule_replay.policy.document import digest


@dataclass(frozen=True)
class Ticket:
    operation: str = field(repr=False)
    change: Change = field(repr=False)


@dataclass(frozen=True)
class Receipt:
    operation: str = field(repr=False)
    binding: str = field(repr=False)
    applied: Route


@dataclass(frozen=True)
class Snapshot:
    source: Literal["primary", "replica"]
    current: Route
    receipt: Receipt | None


@dataclass(frozen=True)
class Attribution:
    writer: Literal["self", "peer", "unknown", "disputed"]
    reason: str


Lookup = Callable[[Ticket], Snapshot | None]
Resolve = Callable[[Ticket, Lookup], Attribution]


def validate_ticket(ticket: Ticket) -> None:
    if not isinstance(ticket, Ticket):
        raise ValueError("전환 요청이 필요합니다.")
    validate_incident(ticket.operation)
    validate_change(ticket.change)
    r = ticket.change.expected
    a = ticket.change.approval
    if (
        r.percent != 0
        or r.revision >= 2**62 - 1
        or (r.bundle, r.generation) != (a.bundle, a.generation)
        or not 0 <= ticket.change.checked_at - a.approved_at < 86400
    ):
        raise ValueError("승인 대상, 개정 번호 또는 승인 시각을 확인하세요.")


def binding(change: Change) -> str:
    """Two workers may send identical changes under distinct operation identifiers."""
    validate_change(change)
    return digest(["canary-change-78", asdict(change)])


def validate_snapshot(view: Snapshot) -> None:
    """Check structure only. Contradictions between well-formed fields remain visible."""
    if not isinstance(view, Snapshot) or view.source not in ("primary", "replica"):
        raise ValueError("조회 결과와 출처를 확인하세요.")
    validate_route(view.current)
    receipt = view.receipt
    if receipt is not None:
        if not isinstance(receipt, Receipt):
            raise ValueError("전환 기록 형식을 확인하세요.")
        validate_incident(receipt.operation)
        validate_incident(receipt.binding)
        validate_route(receipt.applied)
