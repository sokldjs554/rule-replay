"""실습 67. 남은 검토를 분류하고 허용된 요청의 접수 결과를 검증한다."""

from rule_replay.experiments.preflight_inputs import Route
from rule_replay.experiments.triage_inputs import (
    Claim,
    Outcome,
    Plan,
    Read,
    Review,
    validate_proof,
    validate_review,
)


def plan_review(review: Review) -> Plan:
    """승인이 검증되고 재시도 기회가 남은 잠금 사례만 자동 복구한다."""
    validate_review(review)
    if review.intent.route != Route("승인", "verified"):
        return Plan("handoff", "unverified")
    if review.prior.reason != "locked":
        return Plan("handoff", review.prior.reason)
    if review.retries == 1:
        return Plan("handoff", "exhausted")
    return Plan("recover", "locked")


def recover_once(review: Review, claim: Claim, read: Read) -> Outcome:
    """조건부 접수를 최대 한 번 시도하고 기준 원장에서 결과를 확인한다."""
    if not callable(claim) or not callable(read):
        raise ValueError("접수와 조회 함수가 모두 필요합니다.")
    plan = plan_review(review)
    if plan.action == "handoff":
        return Outcome("handoff", plan.reason)

    try:
        changed = claim()
    except BlockingIOError:
        return Outcome("handoff", "locked")
    except TimeoutError:
        # 응답이 끊겨도 저장됐을 수 있어 재전송 없이 원장을 확인한다.
        pass
    else:
        if type(changed) is not bool:
            raise ValueError("조건부 접수 결과는 불리언이어야 합니다.")

    try:
        proof = read()
    except TimeoutError:
        return Outcome("handoff", "timeout")
    except BlockingIOError:
        return Outcome("handoff", "locked")

    validate_proof(proof)
    intent = review.intent
    if proof.source != "primary":
        return Outcome("handoff", "not_primary")
    if proof.binding != intent.binding:
        return Outcome("handoff", "wrong_order")

    state = proof.state
    if state is None:
        return Outcome("handoff", "missing")
    if state.owner is None:
        return Outcome("handoff", "empty" if state.revision == intent.revision else "changed")
    if state.owner != intent.key:
        return Outcome("handoff", "occupied")
    if state.revision != intent.revision + 1:
        return Outcome("handoff", "changed")
    return Outcome("confirm", "matched")
