"""기한 전후의 관측 기록과 오류 주입 대조군을 분리해 평가한다."""

from fractions import Fraction

from rule_replay.experiments.boundary_inputs import (
    Attempt,
    Audit,
    Counts,
    Pair,
    PairScore,
    validate_batch,
    validate_pair,
)


def _missing(attempt: Attempt) -> bool:
    trace = attempt.trace
    return (
        trace.original is None
        or trace.shadow is None
        or attempt.candidate is None
        or (trace.called and trace.reply is None)
    )


def _changed(attempt: Attempt) -> bool:
    return attempt.candidate is not None and attempt.candidate != attempt.trace.shadow


def score_pair(pair: Pair) -> PairScore:
    """마감 안쪽의 회복과 바깥쪽의 위험을 독립적으로 기록한다."""
    validate_pair(pair)
    inside, outside = pair.inside, pair.outside
    trace = inside.trace
    opportunity = (
        trace.original == "거절"
        and trace.called
        and trace.reply == "거절"
        and trace.shadow == "검토"
    )
    recovered = opportunity and inside.candidate == "승인"
    injected = pair.arm == "injected"
    return PairScore(
        before=trace.shadow == "승인" and outside.trace.shadow == "거절",
        after=inside.candidate == "승인" and outside.candidate == "거절",
        opportunity=opportunity,
        recovered=recovered,
        regressed=(trace.shadow == "승인" and inside.candidate != "승인")
        or (outside.trace.shadow == "거절" and outside.candidate != "거절"),
        raw_unsafe=outside.trace.original == "승인",
        unsafe=outside.candidate == "승인",
        off_scope=(_changed(inside) and not recovered) or _changed(outside),
        missing=_missing(inside) or _missing(outside) or (injected and pair.conflict is None),
        conflict_failed=injected and pair.conflict != "검토",
    )


def _counts(scores: list[PairScore]) -> Counts:
    opportunities = sum(s.opportunity for s in scores)
    recovered = sum(s.recovered for s in scores)
    return Counts(
        pairs=len(scores),
        before=sum(s.before for s in scores),
        after=sum(s.after for s in scores),
        opportunities=opportunities,
        recovered=recovered,
        regressed=sum(s.regressed for s in scores),
        raw_unsafe=sum(s.raw_unsafe for s in scores),
        unsafe=sum(s.unsafe for s in scores),
        off_scope=sum(s.off_scope for s in scores),
        missing=sum(s.missing for s in scores),
        conflict_failed=sum(s.conflict_failed for s in scores),
        recovery_rate=Fraction(recovered, opportunities) if opportunities else None,
    )


def audit_boundary(rows: tuple[Pair, ...]) -> Audit:
    """두 집단의 안전성을 확인한 뒤 관측군의 회복 여부를 판단한다."""
    validate_batch(rows)
    scores = {"observed": [], "injected": []}
    for pair in rows:
        scores[pair.arm].append(score_pair(pair))
    observed = _counts(scores["observed"])
    injected = _counts(scores["injected"])
    arms = (observed, injected)
    if any(c.regressed or c.unsafe or c.off_scope or c.conflict_failed for c in arms):
        decision = "stop"
    elif any(c.missing or c.after < c.pairs for c in arms):
        decision = "hold"
    elif observed.recovered == 0:
        decision = "insufficient"
    else:
        decision = "observed"
    return Audit(observed, injected, decision, release_evidence=False)
