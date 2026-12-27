"""Lab 74. Validate shape separately from the learner's consistency checks."""

from collections.abc import Callable
from dataclasses import dataclass, field

from rule_replay.experiments.handoff_backfill_inputs import Fetch
from rule_replay.experiments.handoff_closure_inputs import Finding, History
from rule_replay.experiments.handoff_inputs import Notice, Ticket, validate_notice
from rule_replay.experiments.reservation_inputs import State
from rule_replay.experiments.triage_inputs import Proof, Read, validate_proof


@dataclass(frozen=True)
class Guard:
    ticket: Ticket = field(repr=False)
    through: int
    binding: str = field(repr=False)
    owner: str = field(repr=False)
    revision: int


@dataclass(frozen=True)
class Receipt:
    latest: Notice = field(repr=False)
    through: int
    proof: Proof = field(repr=False)
    closed_at: int | None


Close = Callable[[Guard], Receipt | None]
Lookup = Callable[[str], Receipt | None]
Finalize = Callable[[History, int, Fetch, Read, Close, Lookup], Finding]


def _positive(seq: int) -> bool:
    return type(seq) is int and seq > 0


def validate_guard(guard: Guard) -> None:
    if not isinstance(guard, Guard) or not _positive(guard.through):
        raise ValueError("종결 조건과 보고 순번을 확인하세요.")
    validate_notice(Notice(guard.ticket, "recorded"))
    if guard.ticket.reason == "unverified" or guard.owner is None:
        raise ValueError("승인이 확인된 사건과 접수 키가 필요합니다.")
    validate_proof(Proof(guard.binding, "primary", State(guard.revision, guard.owner)))


def validate_receipt(receipt: Receipt | None) -> None:
    if receipt is None:
        return
    if (
        not isinstance(receipt, Receipt)
        or not isinstance(receipt.latest, Notice)
        or not _positive(receipt.through)
        or (receipt.closed_at is not None and not _positive(receipt.closed_at))
    ):
        raise ValueError("종결 응답과 저장된 순번을 확인하세요.")
    validate_notice(receipt.latest)
    validate_proof(receipt.proof)
