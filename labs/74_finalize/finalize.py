"""실습 74. 원장 확인과 조건부 종결 사이의 변경을 검증한다."""

from rule_replay.experiments.handoff_backfill import restore_gap
from rule_replay.experiments.handoff_backfill_inputs import Fetch, validate_request
from rule_replay.experiments.handoff_closure_inputs import Finding, History
from rule_replay.experiments.handoff_finalize_inputs import (
    Close,
    Guard,
    Lookup,
    Receipt,
    validate_guard,
    validate_receipt,
)
from rule_replay.experiments.handoff_inputs import ticket_for
from rule_replay.experiments.triage_inputs import Read


def verify_receipt(guard: Guard, receipt: Receipt | None) -> Finding:
    """종결 조건과 저장소에서 확인한 최신 상태를 대조한다."""
    validate_guard(guard)
    validate_receipt(receipt)
    if receipt is None:
        return Finding("unknown", "unavailable")

    latest = receipt.latest
    if latest.ticket.incident != guard.ticket.incident:
        return Finding("disputed", "wrong_ticket")
    if latest.ticket != guard.ticket:
        return Finding("disputed", "stale")
    if receipt.through != guard.through:
        return Finding("unknown", "source_changed")
    if latest.action == "hold":
        return Finding("disputed", "conflict")

    proof = receipt.proof
    if proof.source != "primary":
        return Finding("disputed", "not_primary")
    if proof.binding != guard.binding:
        return Finding("disputed", "wrong_order")
    state = proof.state
    if state is None or state.owner != guard.owner or state.revision != guard.revision:
        return Finding("disputed", "ledger_changed")

    if receipt.closed_at is None:
        return Finding("pending", "open")
    if receipt.closed_at != guard.through:
        return Finding("disputed", "stale_marker")
    return Finding("resolved", "closed")


def finalize_once(
    history: History, limit: int, fetch: Fetch, read: Read, close: Close, lookup: Lookup
) -> Finding:
    """원장이 일치하면 한 번만 종결을 요청하고 응답 유실 시 저장 상태를 조회한다."""
    validate_request(history, limit)
    if not all(callable(callback) for callback in (fetch, read, close, lookup)):
        raise ValueError("조회 및 종결 함수가 모두 필요합니다.")

    finding = restore_gap(history, limit, fetch, read)
    if finding != Finding("resolved", "matched"):
        return finding

    event = history.event
    intent = event.intent
    guard = Guard(
        ticket_for(event), history.through, intent.binding, intent.key, intent.revision + 1
    )
    try:
        receipt = close(guard)
    except BlockingIOError:
        return Finding("pending", "close_locked")
    except TimeoutError:
        try:
            receipt = lookup(event.incident)
        except TimeoutError:
            return Finding("unknown", "lookup_timeout")
        except BlockingIOError:
            return Finding("unknown", "lookup_locked")

    return verify_receipt(guard, receipt)
