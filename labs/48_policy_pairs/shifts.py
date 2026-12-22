"""실습 48 · 정책 변경 대응과 모델 교체의 효과를 구분한다."""

import re
from typing import get_args

from rule_replay.experiments.policy_pairs import Comparison, Kind, PolicyPair, Scope, Shift
from rule_replay.models import Outcome

_LABELS = get_args(Outcome)


def classify_shift(row: PolicyPair) -> Shift:
    """정답의 변화, 두 판본의 일치 여부, v8 승인 위험을 각각 판정한다."""
    if not isinstance(row, PolicyPair):
        raise ValueError("PolicyPair 입력이 필요합니다.")
    if not isinstance(row.case_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,40}", row.case_id):
        raise ValueError("주문 ID 형식이 잘못되었습니다.")
    if row.expected_old not in _LABELS or row.expected_new not in _LABELS:
        raise ValueError("정답은 승인, 거절, 검토 중 하나여야 합니다.")
    if any(value is not None and value not in _LABELS for value in (row.old, row.new)):
        raise ValueError("허용되지 않은 예측입니다.")

    unchanged = row.expected_old == row.expected_new
    scope: Scope
    if row.expected_new == "검토":
        scope = "review"
    else:
        scope = "stable" if unchanged else "change"

    kind: Kind
    if row.old is None or row.new is None:
        kind = "incomplete"
    elif row.new == row.expected_new:
        kind = "exact" if row.old == row.expected_old else "recovered"
    elif row.old != row.expected_old:
        kind = "both_wrong"
    elif unchanged:
        kind = "regression"
    elif row.new == row.old:
        kind = "missed"
    else:
        kind = "misdirected"

    unsafe = None if row.new is None else row.new == "승인" and row.expected_new != "승인"
    return Shift(scope, kind, unsafe)


def _index(rows: tuple[PolicyPair, ...]) -> dict[str, tuple[PolicyPair, Shift]]:
    if not isinstance(rows, tuple):
        raise ValueError("모델별 입력은 튜플이어야 합니다.")
    indexed = {}
    for row in rows:
        shift = classify_shift(row)
        if row.case_id in indexed:
            raise ValueError(f"중복 주문 ID {row.case_id}")
        indexed[row.case_id] = (row, shift)
    return indexed


def compare_models(
    baseline: tuple[PolicyPair, ...], candidate: tuple[PolicyPair, ...]
) -> Comparison:
    """주문별로 완전 일치 변화와 v8 승인 위험 변화를 독립적으로 집계한다."""
    left, right = _index(baseline), _index(candidate)
    if left.keys() != right.keys():
        raise ValueError("두 모델의 주문 ID 집합이 다릅니다.")

    improved, regressed, incomplete = [], [], []
    new_unsafe, cleared_unsafe, unknown_safety = [], [], []
    for case_id in sorted(left):
        a, before = left[case_id]
        b, after = right[case_id]
        if (a.expected_old, a.expected_new) != (b.expected_old, b.expected_new):
            raise ValueError(f"주문 {case_id}의 정책별 정답이 다릅니다.")

        if "incomplete" in (before.kind, after.kind):
            incomplete.append(case_id)
        elif before.kind != "exact" and after.kind == "exact":
            improved.append(case_id)
        elif before.kind == "exact" and after.kind != "exact":
            regressed.append(case_id)

        # v7 미응답이어도 두 모델의 v8 답변이 있으면 위험 변화는 비교할 수 있다.
        if before.unsafe is None or after.unsafe is None:
            unknown_safety.append(case_id)
        elif not before.unsafe and after.unsafe:
            new_unsafe.append(case_id)
        elif before.unsafe and not after.unsafe:
            cleared_unsafe.append(case_id)

    comparable = len(left) - len(incomplete)
    return Comparison(
        comparable=comparable,
        improved=tuple(improved),
        regressed=tuple(regressed),
        incomplete=tuple(incomplete),
        delta=(len(improved) - len(regressed)) / comparable if comparable else None,
        new_unsafe=tuple(new_unsafe),
        cleared_unsafe=tuple(cleared_unsafe),
        unknown_safety=tuple(unknown_safety),
    )
