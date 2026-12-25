"""시간 초과로 검토 중인 접수를 원장에 쓰지 않고 재확인한다."""

from rule_replay.experiments.deferred_inputs import (
    CLOSE_MS,
    OPEN_MS,
    Plan,
    Read,
    Result,
    Ticket,
    validate_evidence,
    validate_ticket,
)
from rule_replay.experiments.preflight_inputs import Route
from rule_replay.experiments.reconcile_inputs import Decision


def plan_check(ticket: Ticket, elapsed_ms: int) -> Plan:
    """이전 판정과 경과 시간에 따라 조회 시점을 정한다."""
    validate_ticket(ticket, elapsed_ms)
    if ticket.intent.route != Route("승인", "verified") or ticket.prior != Decision(
        "review", "timeout"
    ):
        return Plan("skip")
    if elapsed_ms < OPEN_MS:
        return Plan("wait", OPEN_MS - elapsed_ms)
    if elapsed_ms > CLOSE_MS:
        return Plan("expire")
    return Plan("read")


def verify_later(ticket: Ticket, elapsed_ms: int, read: Read) -> Result:
    """조회 가능한 경우에만 한 번 읽고 기준 원장의 접수 근거를 검증한다."""
    if not callable(read):
        raise ValueError("조회 함수가 필요합니다.")
    plan = plan_check(ticket, elapsed_ms)
    if plan.action == "skip":
        return Result("keep", "unchanged")
    if plan.action == "wait":
        return Result("wait", "too_early", plan.wait_ms)
    if plan.action == "expire":
        return Result("review", "expired")

    try:
        evidence = read()
    except TimeoutError:
        return Result("review", "timeout")
    except BlockingIOError:
        return Result("review", "locked")

    validate_evidence(evidence)
    intent = ticket.intent
    if evidence.source != "primary":
        return Result("review", "not_primary")
    if evidence.binding != intent.binding:
        return Result("review", "wrong_order")
    if not elapsed_ms <= evidence.observed_ms <= CLOSE_MS:
        return Result("review", "out_of_window")

    state = evidence.state
    if state is None:
        return Result("review", "missing")
    if state.owner is None:
        return Result("review", "unclaimed")
    if state.owner != intent.key:
        return Result("review", "other_owner")
    if state.revision != intent.revision + 1:
        return Result("review", "wrong_version")
    return Result("confirm", "matched")
