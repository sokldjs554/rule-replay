"""새 주문과 새 수치 조건에서의 정답률 변화를 구분한다."""

from collections import Counter
from fractions import Fraction

from rule_replay.experiments.policy_focus import WindowFacts
from rule_replay.experiments.residual import audit_candidate
from rule_replay.experiments.residual_inputs import Trial
from rule_replay.experiments.retest_inputs import (
    Breakdown,
    Delta,
    Retest,
    validate_retest,
    validate_slice,
)
from rule_replay.holdout.retry_pool import Profile


def score_windows(rows: tuple[Trial, ...]) -> Delta:
    """주문별 정답률 차이와 각 조건에 같은 가중치를 준 평균 차이를 구한다."""
    validate_slice(rows)
    if not rows:
        return Delta(0, 0, 0, 0, None, None)

    sizes = Counter()
    net = Counter()
    improved = regressed = 0
    for row in rows:
        prior = row.prior
        before = prior.shadow == prior.expected
        after = row.candidate == prior.expected
        change = int(after) - int(before)
        improved += change > 0
        regressed += change < 0
        sizes[prior.facts] += 1
        net[prior.facts] += change

    micro = Fraction(improved - regressed, len(rows))
    macro = sum(Fraction(net[facts], n) for facts, n in sizes.items()) / len(sizes)
    return Delta(len(rows), len(sizes), improved, regressed, micro, macro)


def _breakdown(rows: tuple[Trial, ...], known: set[WindowFacts]) -> Breakdown:
    """해당 판본의 과거 조건만 기준으로 삼는다."""
    seen, novel = [], []
    for row in rows:
        if row.prior.facts in known:
            seen.append(row)
        else:
            novel.append(row)
    return Breakdown(score_windows(rows), score_windows(tuple(seen)), score_windows(tuple(novel)))


def assess_retest(history: tuple[Profile, ...], rows: tuple[Trial, ...]) -> Retest:
    """두 판본의 안전성을 먼저 검사하고 v8의 새 조건에서 개선 여부를 판단한다."""
    validate_retest(history, rows)
    v7 = _breakdown(
        tuple(r for r in rows if r.prior.version == "v7"),
        {p.v7 for p in history},
    )
    v8 = _breakdown(
        tuple(r for r in rows if r.prior.version == "v8"),
        {p.v8 for p in history if p.v8 is not None},
    )

    audit = audit_candidate(rows)
    if audit.regressed or audit.unsafe or audit.off_scope:
        decision = "stop"
    elif audit.missing or audit.remaining:
        decision = "hold"
    elif not v8.novel.improved:
        decision = "insufficient"
    else:
        decision = "observed"
    return Retest(v7, v8, decision, release_evidence=False)
