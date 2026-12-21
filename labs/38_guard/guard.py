"""실습 38 · 관측 증거와 모델의 완료 주장을 대조합니다."""

from rule_replay.experiments.guard_types import BookingClaim, GuardDecision, MemoryClaim


def guard_booking(claim: BookingClaim) -> GuardDecision:
    """공급사 원장과 발권·취소 알림을 함께 검증하세요."""
    raise NotImplementedError("실습 38 · 예약 완료 검증")


def guard_memory(claim: MemoryClaim) -> GuardDecision:
    """삭제 요청, 8개 경로의 증거와 목적별 동의 이력을 함께 검증하세요."""
    raise NotImplementedError("실습 38 · 삭제 완료 검증")
