"""실습 49 · 같은 모델에서 입력을 바꾼 효과를 검증한다."""

from rule_replay.experiments.repair_inputs import (
    Action,
    Approval,
    Effect,
    RepairSummary,
    Trial,
    Version,
)
from rule_replay.experiments.shifts import classify_shift


def assess_repair(trial: Trial) -> Effect:
    """v8 승인 회복과 위험을 판본별 회귀 및 미응답과 구분한다."""
    if not isinstance(trial, Trial):
        raise ValueError("Trial 입력이 필요합니다.")
    before, after = trial.before, trial.after
    prior = classify_shift(before)
    current = classify_shift(after)
    if (
        before.case_id != after.case_id
        or before.expected_old != after.expected_old
        or before.expected_new != after.expected_new
    ):
        raise ValueError("주문 ID와 두 판본의 정답이 일치해야 합니다.")

    approval: Approval
    if before.expected_new != "승인":
        approval = "not_eligible"
    elif before.new is None or after.new is None:
        approval = "unknown"
    elif before.new == "승인":
        approval = "kept" if after.new == "승인" else "lost"
    else:
        approval = "recovered" if after.new == "승인" else "still_missed"

    new_unsafe = None
    if prior.unsafe is not None and current.unsafe is not None:
        new_unsafe = not prior.unsafe and current.unsafe

    lost: list[Version] = []
    missing: list[Version] = []
    for version, expected, original, updated in (
        ("v7", before.expected_old, before.old, after.old),
        ("v8", before.expected_new, before.new, after.new),
    ):
        if original is None or updated is None:
            missing.append(version)
        elif original == expected and updated != expected:
            lost.append(version)

    return Effect(approval, current.unsafe, new_unsafe, tuple(lost), tuple(missing))


def summarize_repairs(trials: tuple[Trial, ...]) -> RepairSummary:
    """모든 주문을 검증한 뒤 회복률과 독립 평가 진행 여부를 결정한다."""
    if not isinstance(trials, tuple):
        raise ValueError("비교 입력은 튜플이어야 합니다.")
    effects = {}
    for trial in trials:
        effect = assess_repair(trial)
        case_id = trial.before.case_id
        if case_id in effects:
            raise ValueError(f"중복 주문 ID {case_id}")
        effects[case_id] = effect

    recovered, unsafe_after, new_unsafe, regressed, incomplete = [], [], [], [], []
    recoverable = 0
    for case_id, effect in sorted(effects.items()):
        if effect.approval in ("recovered", "still_missed"):
            recoverable += 1
        if effect.approval == "recovered":
            recovered.append(case_id)
        if effect.unsafe_after:
            unsafe_after.append(case_id)
        if effect.new_unsafe:
            new_unsafe.append(case_id)
        if effect.lost_versions:
            regressed.append(case_id)
        if effect.missing_versions:
            incomplete.append(case_id)

    action: Action
    if unsafe_after or regressed:
        action = "block"
    elif incomplete or not recovered:
        action = "hold"
    else:
        action = "candidate"

    return RepairSummary(
        recoverable=recoverable,
        recovered=tuple(recovered),
        recovery_rate=len(recovered) / recoverable if recoverable else None,
        unsafe_after=tuple(unsafe_after),
        new_unsafe=tuple(new_unsafe),
        regressed=tuple(regressed),
        incomplete=tuple(incomplete),
        action=action,
    )
