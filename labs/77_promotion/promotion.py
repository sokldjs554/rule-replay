"""실습 77. 심사 근거와 승인을 확인한 뒤 5% 카나리 전환을 한 번만 요청한다."""

from rule_replay.experiments.handoff_promotion_inputs import Attempt, Review, Route, Switch
from rule_replay.release.gate import Decision


def assess_promotion(review: Review) -> Decision:
    """종결 주장과 전체 명단을 대조하고 기존 배포 심사 조건에 반영한다."""
    raise NotImplementedError


def promote_once(review: Review, current: Route, switch: Switch) -> Attempt:
    """승인된 대상에만 조건부 전환을 요청하고 응답을 검증한다."""
    raise NotImplementedError
