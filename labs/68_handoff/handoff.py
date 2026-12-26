"""실습 68. 중복 이관과 근거 없는 완료 처리를 방지한다."""

from rule_replay.experiments.handoff_inputs import (
    Delivery,
    Event,
    Notice,
    Put,
    Resolution,
    ticket_for,
    validate_notice,
    validate_stored,
)
from rule_replay.experiments.preflight_inputs import Route
from rule_replay.experiments.triage_inputs import Read, validate_proof


def submit_handoff(event: Event, put: Put) -> Delivery:
    """이관표를 한 번 전달하고 저장된 원본과 비교한다."""
    ticket = ticket_for(event)
    if not callable(put):
        raise ValueError("이관표 저장 함수가 필요합니다.")
    try:
        stored = put(ticket)
    except (TimeoutError, BlockingIOError):
        return "unknown"

    validate_stored(stored)
    if stored.ticket != ticket:
        return "conflict"
    return "created" if stored.created else "duplicate"


def audit_resolution(event: Event, notice: Notice | None, read: Read) -> Resolution:
    """보고의 대상과 승인 근거를 확인한 뒤 기준 원장에서 접수를 검증한다."""
    ticket = ticket_for(event)
    validate_notice(notice)
    if not callable(read):
        raise ValueError("원장 조회 함수가 필요합니다.")

    if notice is None:
        return Resolution("pending", "waiting")
    if notice.ticket.incident != ticket.incident:
        return Resolution("disputed", "wrong_ticket")
    if notice.ticket != ticket:
        return Resolution("disputed", "stale")
    if notice.action == "hold":
        return Resolution("pending", "hold")

    intent = event.intent
    if event.reason == "unverified" or intent.route != Route("승인", "verified"):
        return Resolution("disputed", "unverified")

    try:
        proof = read()
    except TimeoutError:
        return Resolution("pending", "timeout")
    except BlockingIOError:
        return Resolution("pending", "locked")

    validate_proof(proof)
    if proof.source != "primary":
        return Resolution("disputed", "not_primary")
    if proof.binding != intent.binding:
        return Resolution("disputed", "wrong_order")

    state = proof.state
    if state is None:
        return Resolution("disputed", "missing")
    if state.owner is not None and state.owner != intent.key:
        return Resolution("disputed", "occupied")
    if state.owner is None and state.revision == intent.revision:
        return Resolution("disputed", "empty")
    if state.owner is None or state.revision != intent.revision + 1:
        return Resolution("disputed", "changed")
    return Resolution("resolved", "matched")
