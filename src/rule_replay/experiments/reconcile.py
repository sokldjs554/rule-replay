"""응답이 끊긴 반품 접수를 원장에 기록된 키와 버전으로 확인한다."""

from rule_replay.experiments.preflight_inputs import Route
from rule_replay.experiments.reconcile_inputs import (
    Decision,
    Probe,
    Retry,
    validate_decision_input,
    validate_recovery_input,
)
from rule_replay.experiments.reservation_inputs import Intent, State

VERIFIED_APPROVAL = Route("승인", "verified")


def decide(intent: Intent, state: State | None, *, retried: bool) -> Decision:
    """원장 상태와 재시도 여부로 다음 동작을 정한다."""
    validate_decision_input(intent, state, retried=retried)
    if intent.route != VERIFIED_APPROVAL:
        return Decision("review", "unverified")
    if state is None:
        return Decision("review", "missing")
    if state.owner == intent.key and state.revision == intent.revision + 1:
        return Decision("confirm", "matched")
    if state.owner is not None and state.owner != intent.key:
        return Decision("review", "occupied")
    if state.owner is not None or state.revision != intent.revision:
        return Decision("review", "changed")
    if retried:
        return Decision("review", "exhausted")
    return Decision("retry", "available")


def recover(intent: Intent, probe: Probe, retry: Retry) -> Decision:
    """최대 한 번 재시도하고 마지막 조회 결과로 접수 여부를 판정한다."""
    validate_recovery_input(intent, probe, retry)
    if intent.route != VERIFIED_APPROVAL:
        return Decision("review", "unverified")

    try:
        first = decide(intent, probe(), retried=False)
        if first.action != "retry":
            return first

        try:
            retry()
        except TimeoutError:
            # 응답이 끊겨도 저장됐을 수 있으므로 원장을 다시 조회한다.
            pass
        return decide(intent, probe(), retried=True)
    except TimeoutError:
        return Decision("review", "timeout")
    except BlockingIOError:
        return Decision("review", "locked")
