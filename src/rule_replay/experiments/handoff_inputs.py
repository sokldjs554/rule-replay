"""Lab 68. Only a bounded evidence summary crosses the ticket queue."""

import re
from collections.abc import Callable
from dataclasses import asdict, dataclass
from typing import Literal, get_args

from rule_replay.experiments.reservation_inputs import Intent, validate_intent
from rule_replay.experiments.triage_inputs import Read
from rule_replay.policy.document import digest

Reason = Literal["occupied", "changed", "missing", "exhausted", "unverified"]
Delivery = Literal["created", "duplicate", "conflict", "unknown"]


@dataclass(frozen=True)
class Event:
    incident: str
    intent: Intent
    reason: Reason
    retries: int


@dataclass(frozen=True)
class Ticket:
    incident: str
    reason: Reason
    retries: int
    evidence: str


@dataclass(frozen=True)
class Stored:
    created: bool
    ticket: Ticket


@dataclass(frozen=True)
class Notice:
    ticket: Ticket
    action: Literal["hold", "recorded"]


@dataclass(frozen=True)
class Resolution:
    status: Literal["pending", "disputed", "resolved"]
    reason: Literal[
        "waiting",
        "hold",
        "wrong_ticket",
        "stale",
        "unverified",
        "timeout",
        "locked",
        "not_primary",
        "wrong_order",
        "missing",
        "empty",
        "occupied",
        "changed",
        "matched",
    ]


Put = Callable[[Ticket], Stored]
Submit = Callable[[Event, Put], Delivery]
Audit = Callable[[Event, Notice | None, Read], Resolution]


def _identifier(value: str) -> bool:
    return isinstance(value, str) and re.fullmatch("[0-9a-f]{64}", value) is not None


def _validate_summary(value: Event | Ticket) -> None:
    if (
        not _identifier(value.incident)
        or value.reason not in get_args(Reason)
        or type(value.retries) is not int
        or value.retries not in (0, 1)
    ):
        raise ValueError("이관 사건, 사유, 재시도 횟수를 확인하세요.")


def ticket_for(event: Event) -> Ticket:
    """Canonical serialization supplied by the queue. An evidence digest is not a signature."""
    if not isinstance(event, Event):
        raise ValueError("이관 사건이 필요합니다.")
    _validate_summary(event)
    item = event.intent
    validate_intent(item)
    seal = digest(
        [
            "handoff-68",
            event.incident,
            item.binding,
            item.key,
            item.revision,
            asdict(item.route),
            event.reason,
            event.retries,
        ]
    )
    return Ticket(event.incident, event.reason, event.retries, seal)


def _validate_ticket(ticket: Ticket) -> None:
    if not isinstance(ticket, Ticket) or not _identifier(ticket.evidence):
        raise ValueError("이관표와 증거 식별자를 확인하세요.")
    _validate_summary(ticket)


def validate_stored(stored: Stored) -> None:
    if not isinstance(stored, Stored) or type(stored.created) is not bool:
        raise ValueError("대기열 응답이 잘못됐습니다.")
    _validate_ticket(stored.ticket)


def validate_notice(notice: Notice | None) -> None:
    if notice is None:
        return
    if not isinstance(notice, Notice) or notice.action not in ("hold", "recorded"):
        raise ValueError("담당자 응답이 잘못됐습니다.")
    _validate_ticket(notice.ticket)
