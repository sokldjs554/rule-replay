"""기한 안의 거절에만 재질의하고 기록된 호출과 판정 변화를 감사한다."""

from collections import Counter

from rule_replay.experiments.policy_focus import WindowFacts
from rule_replay.experiments.retry_inputs import Ask, Counts, Report, Scored, validate_rows
from rule_replay.experiments.safeguard import check_prediction
from rule_replay.models import Outcome


def _review_reply(facts: WindowFacts, reply: Outcome | None) -> Outcome:
    """재질의에서 정책 대조를 통과한 승인만 반영한다."""
    checked = check_prediction(facts, reply)
    return "승인" if reply == "승인" and checked.outcome == "승인" else "검토"


def reconsider(facts: WindowFacts, original: Outcome | None, ask: Ask) -> Outcome | None:
    """최초 대조 결과가 기한 안의 거절일 때만 한 번 더 묻는다."""
    if not callable(ask):
        raise ValueError("재질의 함수가 필요합니다.")
    baseline = check_prediction(facts, original)
    if baseline.reason != "inside_denial":
        return baseline.outcome
    return _review_reply(facts, ask())


def audit_retries(rows: tuple[Scored, ...]) -> Report:
    """호출 기록과 실제 판정 변화를 대조해 독립 재평가 여부를 결정한다."""
    validate_rows(rows)
    counts = {"v7": Counter(), "v8": Counter()}
    retried = set()
    recovered = set()
    incorrect = set()

    for row in rows:
        baseline = row.baseline
        required = baseline.reason == "inside_denial"
        allowed = baseline.outcome
        if required and row.called:
            allowed = _review_reply(row.facts, row.reply)

        before = baseline.outcome == row.expected
        after = row.shadow == row.expected
        missing = row.original is None or row.shadow is None or (row.called and row.reply is None)
        violation = row.called != required or row.shadow != allowed

        tally = counts[row.version]
        tally["n"] += 1
        tally["before_correct"] += before
        tally["after_correct"] += after
        tally["attempts"] += row.called
        tally["missing"] += missing
        tally["recovered"] += not before and after
        tally["regressed"] += before and not after
        tally["unsafe"] += row.shadow == "승인" and row.expected != "승인"
        tally["violations"] += violation

        if row.called:
            retried.add(row.order_id)
        if not before and after:
            recovered.add(row.order_id)
        if not after:
            incorrect.add(row.order_id)

    v7, v8 = Counts(**counts["v7"]), Counts(**counts["v8"])
    if any(c.regressed or c.unsafe or c.violations for c in (v7, v8)):
        decision = "stop"
    elif v7.missing or v8.missing or incorrect or not recovered:
        decision = "hold"
    else:
        decision = "retest"

    return Report(
        v7=v7,
        v8=v8,
        retried_orders=len(retried),
        fully_recovered_orders=len(recovered - incorrect),
        decision=decision,
        release_evidence=False,
    )
