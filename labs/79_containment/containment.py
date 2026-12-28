"""실습 79. 최초 요청이 저장한 5% 경로의 장애를 판정하고 조건부로 복구한다."""

from rule_replay.experiments.handoff_containment_inputs import Attempt, Plan, Restore, Review


def assess_rollback(review: Review) -> Plan:
    """최초 저장 주체와 관측 기록을 대조해 복구, 검토 또는 관측 유지를 결정한다."""
    raise NotImplementedError


def recover_once(review: Review, restore: Restore) -> Attempt:
    """허용된 복구만 한 번 요청하고 응답을 검증한다."""
    raise NotImplementedError
