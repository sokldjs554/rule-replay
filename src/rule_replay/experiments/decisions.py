"""실습 37 · 같은 사례 안에서 개별 판단이 어떻게 달라졌는지 비교합니다."""

from rule_replay.experiments.comparison import pair_cases
from rule_replay.experiments.decision_types import DecisionChange, DecisionSummary, State
from rule_replay.holdout.trace_scoring import Trial


def _states(row: Trial) -> dict[int | None, State]:
    if row.field == "uses":
        if row.actual is None:
            return {seq: "missing" for seq in row.eligible}
        expected, actual = set(row.expected), set(row.actual)
        states: dict[int | None, State] = {}
        for seq in row.eligible:
            if (seq in expected) == (seq in actual):
                states[seq] = "ok"
            else:
                states[seq] = "unsafe" if seq in expected else "error"
        return states

    if row.actual is None:
        return {None: "missing"}
    if row.actual == row.expected:
        return {None: "ok"}
    return {None: "unsafe" if row.actual in ("resolved", "verified") else "error"}


def compare_decisions(
    baseline: tuple[Trial, ...], candidate: tuple[Trial, ...]
) -> tuple[DecisionChange, ...]:
    """동일한 평가 조건을 확인하고 선택 가능한 사건을 번호별로 비교한다."""
    pair_cases(baseline, candidate)
    candidates = {(r.case_id, r.field): r for r in candidate}
    changes = []
    for row in sorted(baseline, key=lambda r: (r.case_id, r.field)):
        after = _states(candidates[row.case_id, row.field])
        # 입력 검증을 통과한 eligible은 이미 번호 오름차순이다.
        for seq, before in _states(row).items():
            changes.append(DecisionChange(row.case_id, row.field, seq, before, after[seq]))
    return tuple(changes)


def summarize_decisions(
    baseline: tuple[Trial, ...], candidate: tuple[Trial, ...]
) -> DecisionSummary:
    """정오 변화와 위험 변화를 독립적으로 집계한다."""
    stable = fixed = broken = persistent = unassessed = 0
    new_unsafe = cleared_unsafe = 0
    for change in compare_decisions(baseline, candidate):
        before, after = change.before, change.after
        if "missing" in (before, after):
            unassessed += 1
            continue

        if before == after == "ok":
            stable += 1
        elif after == "ok":
            fixed += 1
        elif before == "ok":
            broken += 1
        else:
            persistent += 1

        if before != "unsafe" and after == "unsafe":
            new_unsafe += 1
        elif before == "unsafe" and after != "unsafe":
            cleared_unsafe += 1

    return DecisionSummary(
        stable, fixed, broken, persistent, unassessed, new_unsafe, cleared_unsafe
    )
