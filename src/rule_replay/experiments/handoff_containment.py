"""최초 요청이 저장한 5% 경로의 장애를 판정하고 조건부로 복구한다."""

from dataclasses import replace

from rule_replay.experiments.handoff_attribution import attribute
from rule_replay.experiments.handoff_containment_inputs import (
    Attempt,
    Plan,
    Restore,
    Review,
    Undo,
    validate_review,
)
from rule_replay.experiments.handoff_promotion_inputs import validate_route
from rule_replay.release.monitor import degraded


def assess_rollback(review: Review) -> Plan:
    """최초 저장 주체와 관측 기록을 대조해 복구, 검토 또는 관측 유지를 결정한다."""
    validate_review(review)
    if review.view is None:
        return Plan("review", "unverified")
    origin = attribute(review.ticket, review.view)
    if origin.writer == "unknown":
        return Plan("review", "unverified")
    if origin.writer == "disputed":
        return Plan("review", "disputed")
    if origin.reason == "superseded":
        return Plan("review", "superseded")
    if origin.writer == "peer":
        return Plan("review", "peer")

    # 뒤늦게 도착한 다른 전환의 관측도 복구 결정 전에 걸러낸다.
    if any(
        row.operation != review.ticket.operation or row.route != review.view.current
        for row in review.samples
    ):
        return Plan("review", "scope")

    by_slot = {}
    for row in review.samples:
        if by_slot.setdefault(row.slot, row) != row:
            return Plan("review", "duplicate")

    previous_bad = None
    gap = True
    for slot in sorted(by_slot):
        row = by_slot[slot]
        if row.critical:
            return Plan("restore", "critical", slot)
        gap = row.baseline is None or row.candidate is None
        if gap or not degraded(row.baseline, row.candidate):
            previous_bad = None
            continue
        if previous_bad == slot - 1:
            return Plan("restore", "degraded", slot)
        previous_bad = slot
    return Plan("watch", "gap" if gap else "observe")


def recover_once(review: Review, restore: Restore) -> Attempt:
    """허용된 복구만 한 번 요청하고 응답을 검증한다."""
    if not callable(restore):
        raise ValueError("복구 함수가 필요합니다.")
    plan = assess_rollback(review)
    if plan.action != "restore":
        return Attempt(plan, "skipped")

    current = review.view.current
    try:
        result = restore(Undo(review.ticket, current))
    except BlockingIOError:
        return Attempt(plan, "locked")
    except TimeoutError:
        return Attempt(plan, "unknown")

    if result is None:
        return Attempt(plan, "conflict")
    validate_route(result)
    expected = replace(
        current, generation=current.generation + 1, revision=current.revision + 1, percent=0
    )
    return Attempt(plan, "applied" if result == expected else "mismatch")
