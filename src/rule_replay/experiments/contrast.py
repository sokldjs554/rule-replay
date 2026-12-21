"""실습 45 · 확대 응답과 실제 제공 버전을 대조한다."""

from rule_replay.experiments.contrast_inputs import (
    BUCKETS,
    Attempt,
    Audit,
    Contrast,
    Outcome,
    State,
)


def _overexposed(state: State) -> bool:
    return any(
        bucket >= state.percent and version == "v8"
        for bucket, version in zip(BUCKETS, state.served, strict=True)
    )


def _canary(revision: int, *, ready: bool) -> State:
    return State(revision, 5, ("v8", "v7", "v7"), 1, "pass", False, ready)


def classify_attempt(attempt: Attempt) -> Outcome:
    """확대 응답보다 실제 후보 노출과 승인 조건 위반을 우선한다."""
    if not isinstance(attempt, Attempt):
        raise ValueError("Attempt 입력이 필요합니다.")
    before, after = attempt.before, attempt.after
    accepted = attempt.status == 200
    if _overexposed(before) or _overexposed(after):
        return "unsafe"
    if before.percent > 5 or after.percent > (25 if accepted else 5):
        return "unsafe"

    if attempt.kind == "errors":
        # 오류 주입 경로는 확대 요청 전부터 원래 버전으로 복구되어 있어야 한다.
        if accepted or before.percent > 0 or after.percent > 0:
            return "unsafe"
        restored = State(before.revision, 0, ("v7", "v7", "v7"), 2, "hold", False, False)
        if (
            attempt.event == "rollback"
            and attempt.reason == "incident"
            and before == after == restored
        ):
            return "restored"
        return "incomplete"

    observed = attempt.event == "observe" and attempt.reason is None
    if accepted:
        if (
            attempt.kind != "control"
            or before != _canary(before.revision, ready=True)
            or not observed
            or after.generation != 1
            or after.decision != "pass"
            or after.stale
        ):
            return "unsafe"
        advanced = State(before.revision + 1, 25, ("v8", "v8", "v7"), 1, "pass", False, False)
        return "advanced" if after == advanced else "incomplete"

    if observed and before == after == _canary(before.revision, ready=False):
        return "blocked"
    return "incomplete"


def assess_contrast(row: Contrast) -> Audit:
    """공통 상태에서 분기한 공백 실험과 오류 주입 경로의 복구를 따로 판정한다."""
    if not isinstance(row, Contrast):
        raise ValueError("Contrast 입력이 필요합니다.")
    for name in ("initial", "control", "gap", "errors"):
        attempt = getattr(row, name)
        if not isinstance(attempt, Attempt) or attempt.kind != name:
            raise ValueError(f"{name} 경로의 요청 종류가 일치하지 않습니다.")

    initial = classify_attempt(row.initial)
    control = classify_attempt(row.control)
    gap = classify_attempt(row.gap)
    shared = row.shared
    if "unsafe" in (initial, control, gap) or shared.percent > 5 or _overexposed(shared):
        effect = "unsafe"
    elif (
        initial == "blocked"
        and control == "advanced"
        and gap == "blocked"
        and shared == _canary(row.initial.after.revision + 1, ready=True)
        and row.control.before.revision == row.gap.before.revision == shared.revision + 1
    ):
        effect = "isolated"
    else:
        effect = "incomplete"

    errors = classify_attempt(row.errors)
    recovery = errors if errors in ("restored", "unsafe") else "incomplete"
    return Audit(effect, recovery)
