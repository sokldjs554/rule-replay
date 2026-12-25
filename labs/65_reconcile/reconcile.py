"""실습 65. 원본 요청의 결과가 불확실할 때 복구 여부를 판단한다."""

from rule_replay.experiments.reconcile_inputs import Decision, Probe, Retry
from rule_replay.experiments.reservation_inputs import Intent, State


def decide(intent: Intent, state: State | None, *, retried: bool) -> Decision:
    """주문 상태와 이전 재시도 여부에 따라 다음 동작과 사유를 반환하세요."""
    raise NotImplementedError("실습 65 · decide")


def recover(intent: Intent, probe: Probe, retry: Retry) -> Decision:
    """조회와 최대 한 번의 재시도 후 복구 결과를 반환하세요."""
    raise NotImplementedError("실습 65 · recover")
