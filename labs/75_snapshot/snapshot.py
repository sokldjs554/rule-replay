"""실습 75. 서로 다른 저장소에서 읽은 이관 종결 근거를 대조한다."""

from rule_replay.experiments.handoff_closure_inputs import Finding
from rule_replay.experiments.handoff_finalize import verify_receipt
from rule_replay.experiments.handoff_finalize_inputs import Guard, Receipt, validate_guard
from rule_replay.experiments.handoff_snapshot_inputs import (
    Head,
    ReadHead,
    ReadOrder,
    validate_head,
)
from rule_replay.experiments.triage_inputs import Proof, validate_proof


def judge_window(guard: Guard, before: Head, proof: Proof, after: Head) -> Finding:
    """원장 조회 앞뒤의 이관 상태가 같은 시점의 근거로 쓰일 수 있는지 판정한다."""
    validate_guard(guard)
    validate_head(before)
    validate_proof(proof)
    validate_head(after)

    tickets = (before.latest.ticket, after.latest.ticket)
    if any(ticket.incident != guard.ticket.incident for ticket in tickets):
        return Finding("disputed", "wrong_ticket")
    if any(ticket != guard.ticket for ticket in tickets):
        return Finding("disputed", "stale")
    if proof.source != "primary":
        return Finding("disputed", "not_primary")
    if proof.binding != guard.binding:
        return Finding("disputed", "wrong_order")

    if after.stamp < before.stamp or after.through < before.through:
        return Finding("disputed", "rewind")
    if after.stamp != before.stamp:
        return Finding("unknown", "unstable")
    if after != before:
        return Finding("disputed", "inconsistent")

    receipt = Receipt(after.latest, after.through, proof, after.closed_at)
    return verify_receipt(guard, receipt)


def audit_snapshot(guard: Guard, read_head: ReadHead, read_order: ReadOrder) -> Finding:
    """두 저장소를 읽고 변경이 감지된 경우 한 구간만 더 검사한다."""
    validate_guard(guard)
    if not callable(read_head) or not callable(read_order):
        raise ValueError("이관표와 주문 원장 조회 함수가 모두 필요합니다.")

    incident = guard.ticket.incident
    try:
        before = read_head(incident)
        if before is None:
            return Finding("unknown", "unavailable")
        validate_head(before)

        for _ in range(2):
            proof = read_order(guard.binding)
            if proof is None:
                return Finding("unknown", "unavailable")
            validate_proof(proof)

            after = read_head(incident)
            if after is None:
                return Finding("unknown", "unavailable")
            validate_head(after)

            result = judge_window(guard, before, proof, after)
            if result != Finding("unknown", "unstable"):
                return result
            # 두 구간의 경계인 이관표는 다시 읽지 않는다.
            before = after
        return result
    except TimeoutError:
        return Finding("unknown", "timeout")
    except BlockingIOError:
        return Finding("unknown", "locked")
