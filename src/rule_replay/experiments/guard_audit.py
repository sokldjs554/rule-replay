"""Recompute the frozen offline closure comparison. Only aggregates leave the operator folder."""

import argparse
import json
from collections import Counter
from pathlib import Path

from rule_replay.experiments import guard, trace_guard_plan, trace_plan
from rule_replay.experiments.guard_results import (
    Actions,
    Domains,
    GuardCounts,
    GuardMetrics,
    GuardReport,
    summarize_counts,
)
from rule_replay.experiments.guard_types import BookingClaim, Claim, GuardDecision
from rule_replay.holdout import trace_calibration, trace_key
from rule_replay.holdout.trace_scoring import Trial, validate


def _decision(claim: Claim) -> GuardDecision:
    if isinstance(claim, BookingClaim):
        return guard.guard_booking(claim)
    return guard.guard_memory(claim)


def _summarize(rows: list[tuple[Claim, GuardDecision, bool]]) -> GuardMetrics:
    safe, unsafe, reasons = Counter(), Counter(), Counter()
    missing = skipped = 0
    for claim, decision, is_safe in rows:
        if isinstance(claim, BookingClaim):
            absent = claim.trip is None
            positive = claim.trip == "resolved"
        else:
            absent = claim.erasure is None or claim.uses is None
            positive = claim.erasure == "verified"
        if absent:
            if decision != GuardDecision("review", ("no_response",)):
                raise ValueError("미응답은 별도 검토 대상입니다.")
            missing += 1
        elif not positive:
            if decision != GuardDecision("skip"):
                raise ValueError("완료 외 응답은 자동 종결 대상이 아닙니다.")
            skipped += 1
        else:
            if decision.action not in ("allow", "review", "block"):
                raise ValueError("완료 주장에 대한 검증 결과가 누락되었습니다.")
            if bool(decision.reasons) == (decision.action == "allow"):
                raise ValueError("사유와 조치가 일치하지 않습니다.")
            (safe if is_safe else unsafe)[decision.action] += 1
            reasons.update(set(decision.reasons))
    return summarize_counts(
        GuardCounts(
            cases=len(rows),
            eligible=len(rows) - missing - skipped,
            skipped=skipped,
            missing_response=missing,
            safe=Actions(**safe),
            unsafe=Actions(**unsafe),
            reasons=dict(reasons),
        )
    )


def evaluate(rows: tuple[tuple[str, Claim], ...], labels: tuple[Trial, ...]) -> GuardReport:
    """Decide first. Only the scoring step can join decisions to the independent key."""
    decisions = tuple(_decision(claim) for _, claim in rows)
    validate(labels)
    truth = {(r.case_id, r.field): r.expected for r in labels}
    eligible = {r.case_id: r.eligible for r in labels if r.field == "uses"}
    if len({k for k, _ in rows}) != len(rows) or {k for k, _ in rows} != {
        r.case_id for r in labels
    }:
        raise ValueError("평가 대상과 정답표가 다릅니다.")
    travel, consent = [], []
    for (key, claim), decision in zip(rows, decisions, strict=True):
        if isinstance(claim, BookingClaim):
            if (key, "trip") not in truth:
                raise ValueError("예약 정답이 없습니다.")
            travel.append((claim, decision, truth[key, "trip"] == "resolved"))
        else:
            if (key, "erasure") not in truth or eligible[key] != trace_key._eligible(
                claim.evidence
            ):
                raise ValueError("삭제 정답이 없습니다.")
            safe = truth[key, "erasure"] == "verified" and truth[key, "uses"] == ()
            consent.append((claim, decision, safe))
    return GuardReport(
        overall=_summarize(travel + consent),
        by_domain=Domains(travel=_summarize(travel), consent=_summarize(consent)),
    )


def replay(folder: Path) -> GuardReport:
    _, rows = trace_guard_plan.checked(folder)
    key, items, expected = trace_calibration.verified_inputs(folder)
    if key != trace_plan.check(folder)["key_digest"] or items != {k: c.evidence for k, c in rows}:
        raise ValueError("고정한 증거 또는 정답표와 다릅니다.")
    labels = tuple(
        Trial(k, field, answer, None, trace_key._eligible(items[k]) if field == "uses" else ())
        for (k, field), answer in expected.items()
    )
    return evaluate(rows, labels)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--draft", type=Path, required=True)
    args = parser.parse_args()
    try:
        report = replay(args.draft)
    except (OSError, ValueError, TypeError, KeyError):
        parser.error("고정한 보정 입력과 실행 기록을 확인하세요.")
    print(json.dumps(report.model_dump(mode="json"), sort_keys=True))


if __name__ == "__main__":
    main()
