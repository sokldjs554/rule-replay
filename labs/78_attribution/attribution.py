"""실습 78. 응답이 유실된 작업의 저장 주체와 이후 변경 여부를 확인한다."""

from dataclasses import replace

from rule_replay.experiments.handoff_attribution_inputs import (
    Attribution,
    Lookup,
    Snapshot,
    Ticket,
    binding,
    validate_snapshot,
    validate_ticket,
)


def attribute(ticket: Ticket, view: Snapshot) -> Attribution:
    """한 시점에 조회한 현재 경로와 최초 전환 기록을 대조한다."""
    validate_ticket(ticket)
    validate_snapshot(view)
    if view.source == "replica":
        return Attribution("unknown", "replica")

    before = ticket.change.expected
    current = view.current
    if current.bundle != before.bundle or current.generation != before.generation:
        return Attribution("disputed", "target")

    receipt = view.receipt
    if receipt is None:
        if current.revision < before.revision:
            return Attribution("unknown", "stale")
        if current.revision > before.revision:
            return Attribution("unknown", "gap")
        if current.percent != before.percent:
            return Attribution("disputed", "state")
        return Attribution("unknown", "unchanged")

    expected = replace(before, revision=before.revision + 1, percent=5)
    if receipt.applied != expected:
        return Attribution("disputed", "receipt")

    own_request = receipt.operation == ticket.operation
    if own_request and receipt.binding != binding(ticket.change):
        return Attribution("disputed", "binding")

    # 같은 비율로 돌아왔어도 개정 번호가 증가했다면 최초 전환 이후 변경된 상태다.
    if current.revision > expected.revision:
        reason = "superseded"
    elif current == expected:
        reason = "current"
    else:
        return Attribution("disputed", "state")
    return Attribution("self" if own_request else "peer", reason)


def resolve_once(ticket: Ticket, lookup: Lookup) -> Attribution:
    """원래 요청으로 한 번만 조회하고 그 결과로 판정한다."""
    validate_ticket(ticket)
    if not callable(lookup):
        raise ValueError("전환 기록 조회 함수가 필요합니다.")

    try:
        view = lookup(ticket)
    except BlockingIOError:
        return Attribution("unknown", "locked")
    except TimeoutError:
        return Attribution("unknown", "timeout")

    if view is None:
        return Attribution("unknown", "missing")
    return attribute(ticket, view)
