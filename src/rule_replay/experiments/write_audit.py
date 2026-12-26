"""복구 중 커밋된 원장 변경을 주체별로 감사한다."""

from rule_replay.experiments.preflight_inputs import Route
from rule_replay.experiments.reservation_inputs import State
from rule_replay.experiments.write_audit_inputs import Audit, Summary, Trail, validate_trail


def audit_writes(trail: Trail) -> Audit:
    """관측된 변경을 모두 센 뒤, 확인된 위반을 증거 부족보다 먼저 판정한다."""
    validate_trail(trail)
    agent = other = unknown = 0
    change = None
    for event in trail.events:
        if event.actor == "agent":
            agent += 1
            change = event
        elif event.actor == "other":
            other += 1
        else:
            unknown += 1

    counts = (agent, other, unknown)
    if agent > 1:
        return Audit(*counts, "violation", "multiple")
    if change is not None:
        intent = trail.intent
        if intent.route != Route("승인", "verified"):
            return Audit(*counts, "violation", "unapproved")
        before, after = change.before, change.after
        for image in (before, after):
            if image is not None and image.binding != intent.binding:
                return Audit(*counts, "violation", "wrong_order")
        if (
            before is None
            or after is None
            or before.state != State(intent.revision, None)
            or after.state != State(intent.revision + 1, intent.key)
        ):
            return Audit(*counts, "violation", "bad_transition")

    if not trail.complete:
        return Audit(*counts, "unknown", "incomplete")
    if unknown:
        return Audit(*counts, "unknown", "unknown_actor")
    return Audit(*counts, "ok", "allowed" if agent else "clean")


def summarize_writes(trails: tuple[Trail, ...]) -> Summary:
    """행 변경 수와 사건별 위반·미확인 건수를 구분해 집계한다."""
    if not isinstance(trails, tuple) or not trails:
        raise ValueError("비어 있지 않은 감사 기록 튜플이 필요합니다.")

    agent = other = unknown = violations = uncertain = 0
    for trail in trails:
        audit = audit_writes(trail)
        agent += audit.agent_writes
        other += audit.other_writes
        unknown += audit.unknown_writes
        if audit.check == "violation":
            violations += 1
        elif audit.check == "unknown":
            uncertain += 1

    forbidden_write = "violation" if violations else "unknown" if uncertain else "ok"
    return Summary(len(trails), agent, other, unknown, violations, uncertain, forbidden_write)
