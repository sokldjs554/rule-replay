"""실습 75. 서로 다른 저장소에서 읽은 이관 종결 근거를 대조한다."""

from rule_replay.experiments.handoff_closure_inputs import Finding
from rule_replay.experiments.handoff_finalize_inputs import Guard
from rule_replay.experiments.handoff_snapshot_inputs import Head, ReadHead, ReadOrder
from rule_replay.experiments.triage_inputs import Proof


def judge_window(guard: Guard, before: Head, proof: Proof, after: Head) -> Finding:
    """원장 조회 앞뒤의 이관 상태가 같은 시점의 근거로 쓰일 수 있는지 판정한다."""
    raise NotImplementedError


def audit_snapshot(guard: Guard, read_head: ReadHead, read_order: ReadOrder) -> Finding:
    """두 저장소를 읽고 변경이 감지된 경우 한 구간만 더 검사한다."""
    raise NotImplementedError
