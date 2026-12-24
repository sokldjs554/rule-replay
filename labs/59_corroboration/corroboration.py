"""원본 시각과 정책 조항을 근거로 반복 거절을 다시 검증한다."""

from datetime import UTC, timedelta

from rule_replay.experiments.corroboration_inputs import (
    Proposal,
    Source,
    Trace,
    validate_source,
    validate_trace,
)
from rule_replay.experiments.policy_focus import WindowFacts
from rule_replay.models import KST


def rebuild_window(source: Source) -> WindowFacts | None:
    """한국 날짜로 적용 여부를 확인하고 조항의 기준 시점부터 경과량을 계산한다."""
    validate_source(source)
    requested_day = source.requested.astimezone(KST).date()
    if requested_day < source.effective_from:
        return None

    # 수령 기준 조항도 소급 적용 여부는 구매일로 판단한다.
    applicability = "confirmed"
    if source.purchase.astimezone(KST).date() < source.effective_from:
        if source.transition == "new_orders_only":
            return None
        if source.transition == "unspecified":
            applicability = "uncertain"

    start = source.purchase if source.anchor == "purchase" else source.receipt
    if source.unit == "calendar_day":
        days = (requested_day - start.astimezone(KST).date()).days
        return WindowFacts(days, source.limit, "days", source.inclusive, applicability)

    duration = source.requested.astimezone(UTC) - start.astimezone(UTC)
    seconds, remainder = divmod(duration, timedelta(seconds=1))
    if remainder:
        return None
    return WindowFacts(seconds, source.limit * 3600, "seconds", source.inclusive, applicability)


def propose(trace: Trace, source: Source | None) -> Proposal:
    """원자료와 실행 기록의 수치가 모두 일치하는 반복 거절에만 승인을 제안한다."""
    validate_trace(trace)
    if source is not None:
        validate_source(source)

    repeated = (
        trace.original == "거절"
        and trace.called
        and trace.reply == "거절"
        and trace.shadow == "검토"
    )
    if not repeated:
        return Proposal(trace.shadow, "unchanged")
    if source is None:
        return Proposal("검토", "missing_source")
    if trace.binding != source.binding:
        return Proposal("검토", "wrong_source")

    facts = rebuild_window(source)
    if facts is None or facts.applicability != "confirmed":
        return Proposal("검토", "unconfirmed")
    inside = facts.elapsed <= facts.limit if facts.inclusive else facts.elapsed < facts.limit
    if facts != trace.facts or not inside:
        return Proposal("검토", "conflict")
    return Proposal("승인", "corroborated")
