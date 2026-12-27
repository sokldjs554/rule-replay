"""실습 76. 이관 사건 전체의 종결 근거를 하나의 심사 시각에 맞춰 검증한다."""

from rule_replay.experiments.handoff_closure_inputs import Finding
from rule_replay.experiments.handoff_cutoff_inputs import (
    Coverage,
    Pair,
    Scan,
    Span,
    validate_pair,
    validate_scan,
    validate_tick,
)
from rule_replay.experiments.handoff_finalize_inputs import Guard, validate_guard
from rule_replay.experiments.handoff_snapshot import judge_window

_PRIORITY = {"disputed": 0, "unknown": 1, "pending": 2, "resolved": 3}


def certify_span(guard: Guard, first: Scan | None, last: Scan | None) -> Span:
    """두 차례 조회로 종결을 입증할 수 있는 정수 시각 범위를 구한다."""
    validate_guard(guard)
    validate_scan(first)
    validate_scan(last)
    if first is None or last is None:
        return Span(Finding("unknown", "missing"))

    start = max(first.head_at, first.order_at) + 1
    end = min(last.head_at, last.order_at) - 1
    if start > end:
        return Span(Finding("unknown", "no_gap"))

    earlier = judge_window(guard, first.head, first.proof, last.head)
    later = judge_window(guard, first.head, last.proof, last.head)
    if earlier == later == Finding("resolved", "closed"):
        return Span(earlier, start, end)
    return Span(min(earlier, later, key=lambda result: _PRIORITY[result.status]))


def audit_cutoff(guards: tuple[Guard, ...], rows: tuple[Pair, ...], cutoff: int) -> Coverage:
    """사건별 심사 결과를 명단 순으로 반환하고 전체 공통 구간을 구한다."""
    if not isinstance(guards, tuple) or not guards or not isinstance(rows, tuple):
        raise ValueError("비어 있지 않은 기준 명단과 조회 기록 튜플이 필요합니다.")
    validate_tick(cutoff)
    incidents = set()
    bindings = set()
    for guard in guards:
        validate_guard(guard)
        if guard.ticket.incident in incidents or guard.binding in bindings:
            raise ValueError("기준 명단의 사건 또는 주문이 중복되었습니다.")
        incidents.add(guard.ticket.incident)
        bindings.add(guard.binding)

    by_incident = {}
    for row in rows:
        validate_pair(row)
        if row.incident not in incidents or row.incident in by_incident:
            raise ValueError("명단에 없거나 중복된 조회 기록입니다.")
        by_incident[row.incident] = row

    findings = []
    intervals = []
    for guard in guards:
        row = by_incident.get(guard.ticket.incident)
        if row is None:
            findings.append(Finding("unknown", "missing"))
            continue
        span = certify_span(guard, row.first, row.last)
        if span.start is None or span.end is None:
            findings.append(span.finding)
            continue

        intervals.append((span.start, span.end))
        if span.start <= cutoff <= span.end:
            findings.append(span.finding)
        else:
            findings.append(Finding("unknown", "outside"))

    if len(intervals) == len(guards):
        start = max(left for left, _ in intervals)
        end = min(right for _, right in intervals)
        if start <= end:
            return Coverage(tuple(findings), start, end)
    return Coverage(tuple(findings))
