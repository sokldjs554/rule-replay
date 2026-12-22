"""두 판본의 독립 검토 일치도와 최종 정답표."""

import re
from collections import Counter
from fractions import Fraction

from rule_replay.holdout.return_key import Agreement, Answer, Audit, Issue, Ruling, Version, Vote

_VERSIONS: tuple[Version, ...] = ("v7", "v8")
_LABELS = ("승인", "거절", "검토")


def _validate_cell(order_id: str, version: Version) -> None:
    if not isinstance(order_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,40}", order_id):
        raise ValueError("주문 ID 형식이 잘못되었습니다.")
    if version not in _VERSIONS:
        raise ValueError("판본은 v7 또는 v8이어야 합니다.")


def audit_votes(rows: tuple[Vote, ...]) -> Audit:
    """판본별로 보류를 제외한 일치도를 구하고 모든 쟁점을 기록한다."""
    if not isinstance(rows, tuple) or not rows:
        raise ValueError("비어 있지 않은 판정 튜플이 필요합니다.")
    orders = {}
    for row in rows:
        if not isinstance(row, Vote):
            raise ValueError("Vote 객체가 필요합니다.")
        _validate_cell(row.order_id, row.version)
        for value in (row.a, row.b):
            if value is not None and value not in _LABELS:
                raise ValueError("허용되지 않은 판정입니다.")
        versions = orders.setdefault(row.order_id, {})
        if row.version in versions:
            raise ValueError("주문별 판본이 중복되었습니다.")
        versions[row.version] = row
    if any(len(versions) != len(_VERSIONS) for versions in orders.values()):
        raise ValueError("주문마다 두 판본이 필요합니다.")

    agreements = []
    issues = []
    for version in _VERSIONS:
        left, right = Counter(), Counter()
        paired = same = 0
        for order_id, versions in orders.items():
            vote = versions[version]
            if vote.a is None or vote.b is None:
                issues.append(Issue(order_id, version, "deferred"))
                continue
            paired += 1
            left[vote.a] += 1
            right[vote.b] += 1
            if vote.a == vote.b:
                same += 1
            else:
                issues.append(Issue(order_id, version, "disagree"))

        chance = sum(left[label] * right[label] for label in _LABELS)
        denominator = paired**2 - chance
        kappa = Fraction(paired * same - chance, denominator) if denominator else None
        agreements.append(Agreement(version, len(orders), paired, same, kappa))

    issues.sort(key=lambda issue: (issue.order_id, issue.version))
    agreed = len(orders) - len({issue.order_id for issue in issues})
    return Audit(tuple(agreements), tuple(issues), agreed)


def finalize_key(rows: tuple[Vote, ...], rulings: tuple[Ruling, ...]) -> tuple[Answer, ...]:
    """합의를 보존하고 각 쟁점에 근거가 있는 조정을 한 번씩 적용한다."""
    audit = audit_votes(rows)
    if not isinstance(rulings, tuple):
        raise ValueError("조정 결과는 튜플이어야 합니다.")
    pending = {(issue.order_id, issue.version) for issue in audit.issues}
    values = {
        (row.order_id, row.version): row.a for row in rows if row.a == row.b and row.a is not None
    }
    adjusted = set()
    for ruling in rulings:
        if not isinstance(ruling, Ruling):
            raise ValueError("Ruling 객체가 필요합니다.")
        _validate_cell(ruling.order_id, ruling.version)
        cell = (ruling.order_id, ruling.version)
        if cell not in pending:
            raise ValueError("조정 대상이 아니거나 이미 조정한 항목입니다.")
        if (
            ruling.value not in _LABELS
            or not isinstance(ruling.reason, str)
            or not ruling.reason.strip()
        ):
            raise ValueError("유효한 조정 판정과 근거가 필요합니다.")
        pending.remove(cell)
        adjusted.add(cell)
        values[cell] = ruling.value
    if pending:
        raise ValueError("조정이 누락된 항목이 있습니다.")

    return tuple(
        Answer(
            order_id,
            values[order_id, "v7"],
            values[order_id, "v8"],
            tuple(v for v in _VERSIONS if (order_id, v) in adjusted),
        )
        for order_id in sorted({row.order_id for row in rows})
    )
