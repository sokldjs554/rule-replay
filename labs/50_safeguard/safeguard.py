"""실습 50 · 정책 근거로 오판을 막고 기존에 회복한 승인을 추적한다."""

from rule_replay.experiments.policy_focus import WindowFacts
from rule_replay.experiments.repair import assess_repair
from rule_replay.experiments.repair_inputs import Action, Trial
from rule_replay.experiments.safeguard_inputs import Audit, Check, Replay
from rule_replay.models import Outcome


def check_prediction(facts: WindowFacts, prediction: Outcome | None) -> Check:
    """정답표 없이 한 판본의 수치와 적용 여부만 사용한다."""
    if not isinstance(facts, WindowFacts):
        raise ValueError("WindowFacts 입력이 필요합니다.")
    if type(facts.elapsed) is not int or facts.elapsed < 0:
        raise ValueError("경과량은 0 이상의 정수여야 합니다.")
    if type(facts.limit) is not int or facts.limit <= 0:
        raise ValueError("기한은 양의 정수여야 합니다.")
    if facts.unit not in ("days", "seconds") or not isinstance(facts.inclusive, bool):
        raise ValueError("기한 단위 또는 경계 포함 여부가 잘못되었습니다.")
    if facts.applicability not in ("confirmed", "uncertain"):
        raise ValueError("정책 적용 여부가 잘못되었습니다.")
    if prediction is None:
        return Check(None, "missing")
    if prediction not in ("승인", "거절", "검토"):
        raise ValueError("예측이 잘못되었습니다.")
    if facts.applicability == "uncertain":
        return Check("검토", "uncertain")

    inside = facts.elapsed < facts.limit or (facts.inclusive and facts.elapsed == facts.limit)
    if not inside and prediction == "승인":
        return Check("거절", "past_limit")
    if inside and prediction == "거절":
        return Check("검토", "inside_denial")
    return Check(prediction, "unchanged")


def audit_safeguards(rows: tuple[Replay, ...]) -> Audit:
    """두 판본을 각각 대조하고 지표별로 주문을 한 번만 집계한다."""
    if not isinstance(rows, tuple):
        raise ValueError("비교 입력은 튜플이어야 합니다.")

    seen = set()
    recovered, retained = set(), set()
    fixed, regressed = set(), set()
    unsafe, promoted = set(), set()
    unresolved, incomplete = set(), set()

    for row in rows:
        if not isinstance(row, Replay):
            raise ValueError("각 행은 Replay여야 합니다.")
        base, focus, guard = row.baseline, row.focused, row.guarded
        original = assess_repair(Trial(base, focus))
        checked = assess_repair(Trial(focus, guard))
        case_id = base.case_id
        if case_id in seen:
            raise ValueError(f"중복 주문 ID {case_id}")
        seen.add(case_id)

        if original.approval == "recovered":
            recovered.add(case_id)
            if guard.new == "승인":
                retained.add(case_id)
        if original.missing_versions or checked.missing_versions:
            incomplete.add(case_id)

        for expected, before, model, final in (
            (base.expected_old, base.old, focus.old, guard.old),
            (base.expected_new, base.new, focus.new, guard.new),
        ):
            if final is None:
                continue
            if final == "승인" and model != "승인":
                promoted.add(case_id)
            if final == expected:
                if model is not None and model != expected:
                    fixed.add(case_id)
            else:
                unresolved.add(case_id)
                if final == "승인":
                    unsafe.add(case_id)
                if expected in (before, model):
                    regressed.add(case_id)

    action: Action
    if unsafe or promoted or regressed:
        action = "block"
    elif incomplete or unresolved or not recovered:
        action = "hold"
    else:
        action = "candidate"

    return Audit(
        recovered=tuple(sorted(recovered)),
        retained=tuple(sorted(retained)),
        retention_rate=len(retained) / len(recovered) if recovered else None,
        fixed=tuple(sorted(fixed)),
        regressed=tuple(sorted(regressed)),
        unsafe=tuple(sorted(unsafe)),
        promoted=tuple(sorted(promoted)),
        unresolved=tuple(sorted(unresolved)),
        incomplete=tuple(sorted(incomplete)),
        action=action,
    )
