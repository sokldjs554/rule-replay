"""동일한 평가 조건에서 두 판정기의 사례별 통과 여부와 위험 변화를 비교한다."""

from itertools import groupby
from operator import attrgetter

from rule_replay.experiments.paired import Pair, compare_pairs
from rule_replay.experiments.trace_comparison import CasePair, Comparison, Outcome
from rule_replay.holdout.scoring import compare_fields
from rule_replay.holdout.trace_scoring import Finding, Trial


def _outcomes(findings: tuple[Finding, ...]) -> dict[str, Outcome]:
    # compare_fields는 사례 ID와 항목 순으로 정렬한 결과를 반환한다.
    outcomes = {}
    for case_id, group in groupby(findings, key=attrgetter("case_id")):
        fields = tuple(group)
        outcomes[case_id] = Outcome(
            passed=all(f.status == "match" for f in fields),
            unsafe=any(f.unsafe for f in fields),
            unavailable=any(f.status == "unavailable" for f in fields),
        )
    return outcomes


def pair_cases(baseline: tuple[Trial, ...], candidate: tuple[Trial, ...]) -> tuple[CasePair, ...]:
    """비교 가능한 두 실행을 검증하고 사례별로 짝지어 반환한다."""
    before = compare_fields(baseline)
    after = compare_fields(candidate)
    reference = {(r.case_id, r.field): (r.expected, r.eligible) for r in baseline}
    proposed = {(r.case_id, r.field): (r.expected, r.eligible) for r in candidate}
    if reference != proposed:
        raise ValueError("두 실행의 사례, 항목, 정답 또는 선택 가능한 사건 번호가 다릅니다.")

    left, right = _outcomes(before), _outcomes(after)
    return tuple(CasePair(k, left[k], right[k]) for k in sorted(left))


def compare_runs(baseline: tuple[Trial, ...], candidate: tuple[Trial, ...]) -> Comparison:
    """사례별 완전 일치 변화와 관찰 가능한 위험 오판 변화를 집계한다."""
    cases = pair_cases(baseline, candidate)
    paired = compare_pairs(
        tuple(Pair(c.case_id, c.baseline.passed, c.candidate.passed) for c in cases)
    )
    new_unsafe = cleared_unsafe = risk_unassessed = 0
    for case in cases:
        before, after = case.baseline, case.candidate
        if before.unavailable or after.unavailable:
            risk_unassessed += 1
        elif not before.unsafe and after.unsafe:
            new_unsafe += 1
        elif before.unsafe and not after.unsafe:
            cleared_unsafe += 1

    return Comparison(
        paired=paired,
        baseline_unavailable=sum(c.baseline.unavailable for c in cases),
        candidate_unavailable=sum(c.candidate.unavailable for c in cases),
        new_unsafe=new_unsafe,
        cleared_unsafe=cleared_unsafe,
        risk_unassessed=risk_unassessed,
    )
