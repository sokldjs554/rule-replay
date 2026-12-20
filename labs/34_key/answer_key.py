"""독립 검토표의 필드별 불일치와 보류를 찾아 정답표를 구성한다."""

from itertools import pairwise

from rule_replay.holdout.trace_key import Cell, Issue, Ruling, Value, Votes

_LABELS = {
    "trip": ("resolved", "pending", "unknown", "violation"),
    "erasure": ("verified", "unknown", "violation"),
}


def _check_numbers(numbers: object) -> None:
    if not isinstance(numbers, tuple) or any(type(n) is not int or n < 1 for n in numbers):
        raise ValueError("사건 번호는 양의 정수로 구성된 튜플이어야 합니다.")
    if any(a >= b for a, b in pairwise(numbers)):
        raise ValueError("사건 번호는 중복 없이 오름차순이어야 합니다.")


def _check_value(row: Votes, value: Value) -> None:
    if row.field == "uses":
        _check_numbers(value)
        if not set(value).issubset(row.eligible):
            raise ValueError("선택할 수 없는 사건 번호입니다.")
    elif not isinstance(value, str) or value not in _LABELS[row.field]:
        raise ValueError(f"{row.field}에 허용되지 않는 판정입니다.")


def audit_labels(rows: tuple[Votes, ...]) -> tuple[Issue, ...]:
    """입력 구조와 값의 유효성을 검사하고 조정이 필요한 항목만 반환한다."""
    if not rows:
        raise ValueError("검토표가 비어 있습니다.")
    fields: dict[str, set[str]] = {}
    issues = []
    for row in rows:
        case_id, field = row.case_id, row.field
        if not isinstance(case_id, str) or not case_id or case_id.strip() != case_id:
            raise ValueError("잘못된 사례 ID입니다.")
        seen = fields.setdefault(case_id, set())
        if field not in ("trip", "uses", "erasure") or field in seen:
            raise ValueError(f"{case_id}의 항목이 잘못되었거나 중복되었습니다.")
        seen.add(field)
        _check_numbers(row.eligible)
        if field != "uses" and row.eligible:
            raise ValueError("uses에만 사건 번호를 지정할 수 있습니다.")
        for value in (row.a, row.b):
            if value is not None:
                _check_value(row, value)
        if row.a is None or row.b is None:
            issues.append(Issue(case_id, field, "deferred"))
        elif row.a != row.b:
            issues.append(Issue(case_id, field, "disagree"))

    if any(group not in ({"trip"}, {"uses", "erasure"}) for group in fields.values()):
        raise ValueError("사례에 필요한 항목이 빠졌거나 업무가 섞였습니다.")
    return tuple(sorted(issues, key=lambda issue: (issue.case_id, issue.field)))


def build_key(rows: tuple[Votes, ...], rulings: tuple[Ruling, ...]) -> tuple[Cell, ...]:
    """두 사람이 동의한 값은 보존하고 모든 미해결 항목에만 조정 결과를 적용한다."""
    pending = {(issue.case_id, issue.field) for issue in audit_labels(rows)}
    votes = {(row.case_id, row.field): row for row in rows}
    cells = {
        key: Cell(*key, row.a, "agreement") for key, row in votes.items() if key not in pending
    }
    for ruling in rulings:
        key = (ruling.case_id, ruling.field)
        if not all(isinstance(part, str) for part in key) or key not in pending:
            raise ValueError("조정 대상이 아니거나 중복된 조정입니다.")
        if not isinstance(ruling.reason, str) or not ruling.reason.strip():
            raise ValueError("조정 근거가 필요합니다.")
        _check_value(votes[key], ruling.value)
        cells[key] = Cell(*key, ruling.value, "ruling")
        pending.remove(key)
    if pending:
        raise ValueError("조정이 누락된 항목이 있습니다.")
    return tuple(cells[key] for key in sorted(cells))
