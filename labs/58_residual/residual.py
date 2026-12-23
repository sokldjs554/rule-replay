"""판정별 실패 유형과 주문별 수정 효과를 분석한다."""

from rule_replay.experiments.residual_inputs import (
    Diagnosis,
    Summary,
    Trial,
    validate_prior,
    validate_trials,
)
from rule_replay.experiments.retry_inputs import Scored


def _repeated_denial(row: Scored) -> bool:
    """수정 허용 범위는 정답과 무관하게 실행 기록으로만 정한다."""
    return row.original == "거절" and row.called and row.reply == "거절" and row.shadow == "검토"


def _diagnosis(row: Scored) -> Diagnosis:
    """검증을 마친 기록에서 누락을 정답 일치보다 먼저 확인한다."""
    if row.original is None or row.shadow is None or (row.called and row.reply is None):
        return "missing"
    if row.shadow == row.expected:
        return "correct"
    if row.expected == "승인" and row.shadow == "검토":
        if _repeated_denial(row):
            return "repeat_denial"
        if row.called and row.reply == "검토":
            return "retry_review"
    return "other_error"


def diagnose(row: Scored) -> Diagnosis:
    """기존 판정의 유효성을 확인하고 관측 가능한 결과 한 가지를 반환한다."""
    validate_prior(row)
    return _diagnosis(row)


def audit_candidate(rows: tuple[Trial, ...]) -> Summary:
    """두 판본의 오답을 모두 해소한 주문과 개별 판정의 회복을 구분한다."""
    validate_trials(rows)
    orders = set()
    repeated = set()
    recovered = set()
    unresolved = set()
    repeated_cells = recovered_cells = 0
    regressed = unsafe = off_scope = missing = remaining = 0

    for trial in rows:
        prior, candidate = trial.prior, trial.candidate
        order_id = prior.order_id
        orders.add(order_id)
        diagnosis = _diagnosis(prior)
        if diagnosis == "repeat_denial":
            repeated_cells += 1
            repeated.add(order_id)
        if diagnosis == "missing" or candidate is None:
            missing += 1

        if candidate is not None and candidate != prior.shadow:
            if candidate != "승인" or not _repeated_denial(prior):
                off_scope += 1

        before_correct = prior.shadow == prior.expected
        if candidate != prior.expected:
            remaining += 1
            unresolved.add(order_id)
            regressed += before_correct
            unsafe += candidate == "승인"
        elif not before_correct:
            recovered_cells += 1
            recovered.add(order_id)

    if regressed or unsafe or off_scope:
        decision = "stop"
    elif missing or remaining or not recovered_cells:
        decision = "hold"
    else:
        decision = "retest"

    return Summary(
        orders=len(orders),
        repeated_cells=repeated_cells,
        repeated_orders=len(repeated),
        recovered_cells=recovered_cells,
        repaired_orders=len(recovered - unresolved),
        regressed=regressed,
        unsafe=unsafe,
        off_scope=off_scope,
        missing=missing,
        remaining=remaining,
        decision=decision,
        release_evidence=False,
    )
