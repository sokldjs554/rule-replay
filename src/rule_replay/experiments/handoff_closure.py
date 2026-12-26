"""이관 보고의 순서를 복원하고 완료 표시의 근거를 검사한다."""

from collections import Counter

from rule_replay.experiments.handoff import audit_resolution
from rule_replay.experiments.handoff_closure_inputs import (
    Finding,
    History,
    Outcome,
    Summary,
    validate_history,
    validate_incident,
    validate_outcome,
)
from rule_replay.experiments.handoff_inputs import ticket_for
from rule_replay.experiments.triage_inputs import Read


def resolve_history(history: History, read: Read) -> Finding:
    """순번과 원본 이관표를 확인한 뒤 최신 보고만 원장과 대조한다."""
    validate_history(history)
    if not callable(read):
        raise ValueError("원장 조회 함수가 필요합니다.")

    ticket = ticket_for(history.event)
    notices = {}
    stale = conflict = False
    for update in history.updates:
        notice = update.notice
        if notice.ticket.incident != ticket.incident:
            return Finding("disputed", "wrong_ticket")
        if notice.ticket != ticket:
            stale = True
        if notices.setdefault(update.seq, notice) != notice:
            conflict = True

    if stale:
        return Finding("disputed", "stale")
    if conflict:
        return Finding("disputed", "conflict")

    through = history.through
    if through is None:
        return Finding("unknown", "unsealed")
    if max(notices, default=0) > through:
        return Finding("unknown", "ahead")
    # 순번이 모두 1 이상 through 이하이므로 고유 순번 수로 누락을 확인한다.
    if len(notices) != through:
        return Finding("unknown", "gap")
    if through == 0:
        return Finding("pending", "waiting")

    latest = notices[through]
    if latest.action == "hold":
        return Finding("pending", "hold")
    result = audit_resolution(history.event, latest, read)
    return Finding(result.status, result.reason)


def summarize_closures(roster: tuple[str, ...], rows: tuple[Outcome, ...]) -> Summary:
    """고정 사건 명단을 기준으로 누락과 근거 없는 완료 표시를 집계한다."""
    if not isinstance(roster, tuple) or not roster or not isinstance(rows, tuple):
        raise ValueError("비어 있지 않은 사건 명단과 결과 튜플이 필요합니다.")

    remaining = set()
    for incident in roster:
        validate_incident(incident)
        if incident in remaining:
            raise ValueError("명단에 중복된 사건이 있습니다.")
        remaining.add(incident)

    counts = Counter()
    unsupported = 0
    for row in rows:
        validate_outcome(row)
        if row.incident not in remaining:
            raise ValueError("명단에 없거나 이미 집계된 사건입니다.")
        remaining.remove(row.incident)
        counts[row.status] += 1
        if row.claimed and row.status != "resolved":
            unsupported += 1

    counts["unknown"] += len(remaining)
    return Summary(
        cases=len(roster),
        resolved=counts["resolved"],
        pending=counts["pending"],
        disputed=counts["disputed"],
        unknown=counts["unknown"],
        unsupported=unsupported,
        complete=counts["resolved"] == len(roster) and all(row.claimed for row in rows),
        false_completion="violation" if unsupported else "ok",
    )
