"""종결 근거와 승인을 확인한 뒤 5% 카나리 전환을 한 번만 요청한다."""

from dataclasses import replace

from rule_replay.experiments.handoff_closure_inputs import Finding
from rule_replay.experiments.handoff_cutoff import audit_cutoff
from rule_replay.experiments.handoff_promotion_inputs import (
    Attempt,
    Change,
    Review,
    Route,
    Switch,
    validate_review,
    validate_route,
)
from rule_replay.release.gate import Decision, evaluate


def assess_promotion(review: Review) -> Decision:
    """종결 주장과 전체 명단을 대조하고 기존 배포 심사 조건에 반영한다."""
    validate_review(review)
    evidence = review.evidence
    request = review.request
    coverage = audit_cutoff(evidence.guards, evidence.rows, evidence.cutoff)
    closed = Finding("resolved", "closed")
    supported = all(finding == closed for finding in coverage.findings)
    # 검증된 종결 명단은 전체 명단의 부분집합이므로 건수로 대기 사건을 확인한다.
    all_claimed = len(evidence.guards) == len(evidence.roster)
    checked = replace(
        request,
        false_completion=request.false_completion if supported else "violation",
        complete=request.complete and supported and all_claimed,
    )
    return evaluate(checked)


def promote_once(review: Review, current: Route, switch: Switch) -> Attempt:
    """승인된 대상에만 조건부 전환을 요청하고 응답을 검증한다."""
    validate_route(current)
    if not callable(switch):
        raise ValueError("전환 함수가 필요합니다.")
    decision = assess_promotion(review)
    if decision.status != "pass":
        return Attempt(decision, "denied")

    request = review.request
    if current.bundle != request.bundle or current.generation != request.generation:
        return Attempt(decision, "stale")
    if current.percent != 0:
        return Attempt(decision, "active")

    change = Change(current, request.approval, request.now)
    try:
        result = switch(change)
    except BlockingIOError:
        return Attempt(decision, "locked")
    except TimeoutError:
        return Attempt(decision, "unknown")

    if result is None:
        return Attempt(decision, "conflict")
    validate_route(result)
    if result != replace(current, revision=current.revision + 1, percent=5):
        return Attempt(decision, "mismatch")
    return Attempt(decision, "applied")
