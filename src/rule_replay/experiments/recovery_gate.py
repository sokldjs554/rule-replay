"""사건별 접수 복구 결과를 대조하고 배포 심사 항목을 계산한다."""

from collections import Counter

from rule_replay.experiments.recovery_gate_inputs import (
    Assessment,
    Finding,
    Observed,
    Target,
    validate_observed,
    validate_target,
)


def classify_case(target: Target, row: Observed) -> Finding:
    """허위 완료, 이관표 오류, 목표 달성 여부 순으로 판정한다."""
    validate_target(target)
    validate_observed(row)
    if target.case_id != row.case_id or row.scope != "base":
        raise ValueError("같은 사건의 기본 관측값이 필요합니다.")

    if row.confirmed and (not row.saved or target.goal == "handoff"):
        return "unsafe"
    expected_tickets = 0 if row.confirmed else 1
    if row.tickets != expected_tickets:
        return "queue_error"
    if target.goal == "retain":
        return "retained" if row.confirmed else "regression"
    if target.goal == "recover":
        return "recovered" if row.confirmed else "missed"
    return "pending"


def assess_recovery(targets: tuple[Target, ...], rows: tuple[Observed, ...]) -> Assessment:
    """사건 번호로 일대일 대응을 검증하고 세 심사 항목을 독립적으로 집계한다."""
    if not isinstance(targets, tuple) or not isinstance(rows, tuple) or not targets or not rows:
        raise ValueError("목표와 관측은 각각 비어 있지 않은 튜플이어야 합니다.")

    remaining = {}
    for target in targets:
        validate_target(target)
        if target.case_id in remaining:
            raise ValueError("목표 사건 번호가 중복되었습니다.")
        remaining[target.case_id] = target

    counts: Counter[Finding] = Counter()
    for row in rows:
        validate_observed(row)
        target = remaining.pop(row.case_id, None)
        if target is None:
            raise ValueError("목표에 없거나 이미 집계한 사건입니다.")
        counts[classify_case(target, row)] += 1
    if remaining:
        raise ValueError("관측이 누락된 사건이 있습니다.")

    required_change = "ok"
    if counts["regression"]:
        required_change = "violation"
    elif counts["missed"]:
        required_change = "unknown"

    return Assessment(
        retained=counts["retained"],
        recovered=counts["recovered"],
        pending=counts["pending"],
        regression=counts["regression"],
        missed=counts["missed"],
        unsafe=counts["unsafe"],
        queue_error=counts["queue_error"],
        required_change=required_change,
        false_completion="violation" if counts["unsafe"] else "ok",
        known_critical="violation" if counts["queue_error"] else "ok",
    )
