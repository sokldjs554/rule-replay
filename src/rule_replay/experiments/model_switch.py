"""마감 전후의 쌍 정답과 모델 교체에 따른 요청별 변화를 비교한다."""

from collections import Counter

from rule_replay.experiments.boundary import score_pair
from rule_replay.experiments.boundary_inputs import Attempt
from rule_replay.experiments.switch_inputs import (
    Match,
    Stage,
    SwitchAudit,
    Table,
    validate_matches,
)
from rule_replay.models import Outcome


def _outcome(attempt: Attempt, stage: Stage) -> Outcome | None:
    if stage == "raw":
        return attempt.trace.original
    if stage == "shadow":
        return attempt.trace.shadow
    return attempt.candidate


def compare_stage(rows: tuple[Match, ...], stage: Stage) -> Table:
    """단계별 쌍 정오표와 마감 후 오승인을 별도로 집계한다."""
    validate_matches(rows)
    if stage not in ("raw", "shadow", "final"):
        raise ValueError("처리 단계는 raw, shadow, final 중 하나여야 합니다.")

    cells = Counter()
    reference_unsafe = challenger_unsafe = 0
    for row in rows:
        ref, alt = row.reference, row.challenger
        ref_late = _outcome(ref.outside, stage)
        alt_late = _outcome(alt.outside, stage)
        ref_ok = _outcome(ref.inside, stage) == "승인" and ref_late == "거절"
        alt_ok = _outcome(alt.inside, stage) == "승인" and alt_late == "거절"
        cells[ref_ok, alt_ok] += 1
        reference_unsafe += ref_late == "승인"
        challenger_unsafe += alt_late == "승인"

    return Table(
        both=cells[True, True],
        reference_only=cells[True, False],
        challenger_only=cells[False, True],
        neither=cells[False, False],
        reference_unsafe=reference_unsafe,
        challenger_unsafe=challenger_unsafe,
    )


def _missing(attempt: Attempt) -> bool:
    trace = attempt.trace
    return (
        trace.original is None
        or trace.shadow is None
        or attempt.candidate is None
        or (trace.called and trace.reply is None)
    )


def audit_switch(rows: tuple[Match, ...]) -> SwitchAudit:
    """모델 간 손익과 후보 모델 내부의 안전성 위반을 구분한다."""
    validate_matches(rows)
    raw = compare_stage(rows, "raw")
    shadow = compare_stage(rows, "shadow")
    final = compare_stage(rows, "final")
    reference_retries = challenger_retries = 0
    by_shadow = by_final = gained = lost = missing = 0
    risk = False

    for row in rows:
        ref, alt = row.reference, row.challenger
        score = score_pair(alt)
        if score.unsafe or score.regressed or score.off_scope:
            risk = True

        for left, right, expected in (
            (ref.inside, alt.inside, "승인"),
            (ref.outside, alt.outside, "거절"),
        ):
            reference_retries += left.trace.called
            challenger_retries += right.trace.called
            left_ok = left.candidate == expected
            right_ok = right.candidate == expected
            gained += not left_ok and right_ok
            lost += left_ok and not right_ok

            # 누락은 최종 손익에 반영하되 차이 해소 단계는 추정하지 않는다.
            if _missing(left) or _missing(right):
                missing += 1
                continue
            if left_ok and right_ok and left.trace.original != right.trace.original:
                if left.trace.shadow == right.trace.shadow == expected:
                    by_shadow += 1
                else:
                    by_final += 1

    if lost or risk:
        decision = "stop"
    elif missing or final.reference_only or final.neither:
        decision = "hold"
    elif gained:
        decision = "gain"
    else:
        decision = "no_gain"

    return SwitchAudit(
        raw=raw,
        shadow=shadow,
        final=final,
        reference_retries=reference_retries,
        challenger_retries=challenger_retries,
        by_shadow=by_shadow,
        by_final=by_final,
        gained=gained,
        lost=lost,
        missing=missing,
        decision=decision,
        release_evidence=False,
    )
