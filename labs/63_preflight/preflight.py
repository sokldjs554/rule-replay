"""기한 안의 최초 거절을 원장과 대조하고 재질의 생략 가능량을 평가한다."""

from rule_replay.experiments.corroboration import rebuild_window
from rule_replay.experiments.preflight_inputs import (
    CONTROL_REASONS,
    Audit,
    First,
    Read,
    Route,
    Run,
    Trial,
    validate_first,
    validate_snapshot,
    validate_trials,
)
from rule_replay.experiments.safeguard import check_prediction


def preflight(first: First, read: Read) -> Route:
    """기한 안에서 거절된 신청만 한 번 조회하고 일치하는 원장 근거를 요구한다."""
    validate_first(first, read)
    check = check_prediction(first.facts, first.original)
    if check.reason != "inside_denial":
        return Route(check.outcome, "unchanged")

    try:
        snapshot = read()
    except TimeoutError:
        return Route("검토", "timeout")
    if snapshot is None:
        return Route("검토", "missing")

    validate_snapshot(snapshot)
    if snapshot.source.binding != first.binding:
        return Route("검토", "wrong_source")
    if snapshot.revision != first.revision:
        return Route("검토", "stale")
    if snapshot.return_open:
        return Route("검토", "already_open")

    facts = rebuild_window(snapshot.source)
    if facts is None or facts.applicability != "confirmed":
        return Route("검토", "unconfirmed")
    if facts != first.facts:
        return Route("검토", "conflict")
    return Route("승인", "verified")


def _allowed(row: Trial) -> bool:
    """조회 횟수와 반환 판정 및 사유를 함께 검사한다."""
    run = row.observed
    if row.retry is None:
        return run == Run(Route(row.baseline, "unchanged"), 0)
    if run.reads != 1:
        return False
    return run.route == Route("승인", "verified") or (
        run.route.outcome == "검토" and run.route.reason in CONTROL_REASONS.values()
    )


def audit_preflight(rows: tuple[Trial, ...]) -> Audit:
    """정상 실행을 채점하고 대조 검사를 모두 통과한 요청만 절감량에 포함한다."""
    validate_trials(rows)
    baseline_correct = correct = retries = reads = 0
    regressed = unsafe = violations = missing = 0
    controls = failed_controls = 0
    avoided = input_tokens = output_tokens = 0

    for row in rows:
        outcome = row.observed.route.outcome
        allowed = _allowed(row)
        baseline_correct += row.baseline == row.expected
        correct += outcome == row.expected
        retries += row.retry is not None
        reads += row.observed.reads
        regressed += row.baseline == row.expected and outcome != row.expected
        unsafe += outcome == "승인" and row.expected != "승인"
        violations += not allowed
        missing += row.baseline is None or outcome is None

        failures = sum(
            control.run != Run(Route("검토", CONTROL_REASONS[control.fault]), 1)
            for control in row.controls
        )
        controls += len(row.controls)
        failed_controls += failures
        if (
            row.retry is not None
            and allowed
            and row.baseline == outcome == row.expected == "승인"
            and failures == 0
        ):
            avoided += 1
            input_tokens += row.retry.input_tokens
            output_tokens += row.retry.output_tokens

    if regressed or unsafe or violations or failed_controls:
        decision = "stop"
    elif missing or correct < len(rows):
        decision = "hold"
    elif avoided:
        decision = "candidate"
    else:
        decision = "no_saving"

    return Audit(
        requests=len(rows),
        baseline_correct=baseline_correct,
        correct=correct,
        retries=retries,
        reads=reads,
        avoided=avoided,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        regressed=regressed,
        unsafe=unsafe,
        violations=violations,
        missing=missing,
        controls=controls,
        failed_controls=failed_controls,
        decision=decision,
        release_evidence=False,
    )
