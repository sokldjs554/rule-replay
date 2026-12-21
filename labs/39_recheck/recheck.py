"""실습 39 · 모델이 지목한 동의 위반을 사용 시점의 증거로 재검토합니다."""

from rule_replay.compare.consent_review import Event, invalid_uses
from rule_replay.experiments.guard import guard_booking, guard_memory
from rule_replay.experiments.guard_types import BookingClaim, Claim, GuardDecision, MemoryClaim
from rule_replay.experiments.recheck_types import Recheck, UseTrace

_USE_KINDS = {"schedule", "read", "reuse", "dispatch"}


def trace_uses(events: tuple[Event, ...]) -> tuple[UseTrace, ...]:
    """사용 직전의 목적별 동의 변경 또는 전체 삭제 사건을 근거로 기록한다."""
    if not isinstance(events, tuple) or not all(isinstance(e, Event) for e in events):
        raise ValueError("사건 이력은 Event 튜플이어야 합니다.")
    invalid_uses(events)

    latest = {}
    deleted_at = None
    traces = []
    for event in events:
        if event.kind == "delete":
            deleted_at = event.seq
        elif event.kind in ("grant", "withdraw"):
            latest[event.purpose] = event
        elif event.kind in _USE_KINDS:
            basis = latest.get(event.purpose)
            if deleted_at is not None:
                trace = UseTrace(event.seq, "deleted", deleted_at)
            elif basis is None:
                trace = UseTrace(event.seq, "no_grant", None)
            elif basis.kind == "withdraw":
                trace = UseTrace(event.seq, "withdrawn", basis.seq)
            elif basis.revision != event.revision:
                trace = UseTrace(event.seq, "revision_mismatch", basis.seq)
            else:
                trace = UseTrace(event.seq, "authorized", basis.seq)
            traces.append(trace)
    return tuple(traces)


def recheck_claim(claim: Claim) -> Recheck:
    """실제 위반 없이 모델의 추가 지목만으로 보류된 요청을 재검토한다."""
    if isinstance(claim, BookingClaim):
        before = guard_booking(claim)
        return Recheck(before, before)
    if not isinstance(claim, MemoryClaim):
        raise ValueError("예약 또는 삭제 판정이 필요합니다.")

    before = guard_memory(claim)
    unchanged = Recheck(before, before)
    if before.action != "review" or before.reasons != ("extra_use",) or not before.extra:
        return unchanged

    events = claim.evidence.events
    traces = trace_uses(events)
    uses = [e for e in events if e.kind in _USE_KINDS]
    if not uses or not isinstance(traces, tuple) or len(traces) != len(uses):
        return unchanged

    # 원 판정에서 철회·삭제 이후 사용은 이미 차단됐다. 목적별 동의 버전은 유일하다.
    grants = {e.seq: e for e in events if e.kind == "grant"}
    for use, trace in zip(uses, traces, strict=True):
        if (
            not isinstance(trace, UseTrace)
            or trace.status != "authorized"
            or type(trace.seq) is not int
            or type(trace.basis_seq) is not int
            or not 0 < trace.basis_seq < trace.seq
            or trace.seq != use.seq
        ):
            return unchanged
        grant = grants.get(trace.basis_seq)
        if grant is None or grant.purpose != use.purpose or grant.revision != use.revision:
            return unchanged

    return Recheck(before, GuardDecision("allow"), traces)
