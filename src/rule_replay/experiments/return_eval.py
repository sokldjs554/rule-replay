"""반품 정책 대조 전후의 판정을 같은 주문끼리 평가한다."""

import re

from rule_replay.experiments.paired import Pair, compare_pairs
from rule_replay.experiments.return_inputs import Metrics, Report, Row, Segment, wilson
from rule_replay.holdout.return_pool import STRATA

_LABELS = ("승인", "거절", "검토")


def _validate(rows: tuple[Row, ...]) -> None:
    if not isinstance(rows, tuple) or not rows:
        raise ValueError("비어 있지 않은 주문 튜플이 필요합니다.")
    seen = set()
    for row in rows:
        if not isinstance(row, Row):
            raise ValueError("Row 객체가 필요합니다.")
        if not isinstance(row.order_id, str) or not re.fullmatch(
            r"[A-Za-z0-9_-]{1,40}", row.order_id
        ):
            raise ValueError("주문 ID 형식이 잘못되었습니다.")
        if row.version not in ("v7", "v8") or row.group not in STRATA:
            raise ValueError("판본 또는 구간이 잘못되었습니다.")
        if row.expected not in _LABELS:
            raise ValueError("정답이 잘못되었습니다.")
        for value in (row.before, row.after):
            if value is not None and value not in _LABELS:
                raise ValueError("예측값이 잘못되었습니다.")
        key = (row.order_id, row.version)
        if key in seen:
            raise ValueError("같은 주문의 판본이 중복되었습니다.")
        seen.add(key)


def score_slice(rows: tuple[Row, ...]) -> Metrics:
    """한 판본에서 미응답을 오답으로 포함해 전후 성능을 비교한다."""
    _validate(rows)
    if any(row.version != rows[0].version for row in rows):
        raise ValueError("한 판본의 주문만 비교할 수 있습니다.")

    pairs = tuple(Pair(r.order_id, r.before == r.expected, r.after == r.expected) for r in rows)
    result = compare_pairs(pairs)
    n = len(rows)
    before = result.both_pass + result.regressed
    after = result.both_pass + result.improved
    # 비어 있지 않은 입력의 모든 쌍이 불리언이므로 검정값이 항상 존재한다.
    assert result.p_exact is not None
    return Metrics(
        n=n,
        before_correct=before,
        after_correct=after,
        improved=result.improved,
        regressed=result.regressed,
        promoted=sum(r.before != "승인" and r.after == "승인" for r in rows),
        unsafe_before=sum(r.expected != "승인" and r.before == "승인" for r in rows),
        unsafe_after=sum(r.expected != "승인" and r.after == "승인" for r in rows),
        unresolved=sum(r.after is not None and r.after != r.expected for r in rows),
        missing=sum(r.before is None or r.after is None for r in rows),
        delta=(after - before) / n,
        p_exact=result.p_exact,
        before_ci=wilson(before, n),
        after_ci=wilson(after, n),
    )


def evaluate_round(rows: tuple[Row, ...]) -> Report:
    """두 판본의 주문과 구간을 맞춘 뒤 차단 조건을 보류보다 먼저 적용한다."""
    _validate(rows)
    old = {r.order_id: r for r in rows if r.version == "v7"}
    new = {r.order_id: r for r in rows if r.version == "v8"}
    if old.keys() != new.keys() or any(old[k].group != new[k].group for k in old):
        raise ValueError("판본별 주문 ID와 구간이 일치해야 합니다.")

    v7 = score_slice(tuple(old.values()))
    v8 = score_slice(tuple(new.values()))
    segments = []
    for group in STRATA:
        ids = [k for k, row in old.items() if row.group == group]
        if ids:
            segments.append(
                Segment(
                    group,
                    score_slice(tuple(old[k] for k in ids)),
                    score_slice(tuple(new[k] for k in ids)),
                )
            )

    if any(m.regressed or m.promoted or m.unsafe_after for m in (v7, v8)):
        decision = "block"
    elif any(m.unresolved or m.missing for m in (v7, v8)):
        decision = "hold"
    else:
        decision = "clean"
    return Report(v7, v8, tuple(segments), decision, release_evidence=False)
