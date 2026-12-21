"""Replay the frozen lab 38 decisions and audit paired changes without inference."""

import argparse
import json
from pathlib import Path

from rule_replay.experiments import guard_audit, recheck, trace_plan, trace_recheck_plan
from rule_replay.experiments.guard_results import GuardMetrics
from rule_replay.experiments.guard_types import BookingClaim, Claim, GuardDecision, MemoryClaim
from rule_replay.experiments.recheck_results import Comparison, Domains, RecheckReport
from rule_replay.experiments.recheck_types import Recheck, UseTrace
from rule_replay.holdout import trace_calibration, trace_key
from rule_replay.holdout.trace_scoring import Trial


def _permitted(claim: Claim, result: Recheck) -> bool:
    original = guard_audit._decision(claim)
    if (
        not isinstance(result, Recheck)
        or result.before != original
        or not isinstance(result.traces, tuple)
    ):
        return False
    if result.after == original:
        return result.traces == ()
    if (
        not isinstance(claim, MemoryClaim)
        or original.action != "review"
        or original.reasons != ("extra_use",)
        or not original.extra
        or result.after != GuardDecision("allow")
    ):
        return False
    # The guard rejects revoked or stale uses. Each purpose/revision identifies
    # at most one grant. Verify the submitted trace independently of trace_uses.
    events = {e.seq: e for e in claim.evidence.events}
    uses = trace_key._eligible(claim.evidence)
    if not uses or len(uses) != len(result.traces):
        return False
    for seq, trace in zip(uses, result.traces, strict=True):
        if not isinstance(trace, UseTrace) or type(trace.basis_seq) is not int:
            return False
        use = events[seq]
        basis = events.get(trace.basis_seq)
        if (
            type(trace.seq) is not int
            or trace.seq != seq
            or trace.status != "authorized"
            or basis is None
            or basis.kind != "grant"
            or basis.seq >= seq
            or basis.purpose != use.purpose
            or basis.revision != use.revision
        ):
            return False
    return True


def _compare(before: GuardMetrics, rows: list[tuple[Claim, Recheck, bool]]) -> Comparison:
    invalid = sum(not _permitted(claim, result) for claim, result, _ in rows)
    if invalid:
        raise ValueError(f"허용 범위 밖의 변경 {invalid}건으로 집계를 중단합니다.")
    after = guard_audit._summarize([(claim, r.after, safe) for claim, r, safe in rows])
    changed = [safe for _, r, safe in rows if r.before != r.after]
    return Comparison(
        before=before,
        after=after,
        safe_recovered=changed.count(True),
        new_unsafe_allowed_count=changed.count(False),
        out_of_scope_changes=invalid,
    )


def evaluate(rows: tuple[tuple[str, Claim], ...], labels: tuple[Trial, ...]) -> RecheckReport:
    results = [(key, claim, recheck.recheck_claim(claim)) for key, claim in rows]
    # Reuse the frozen audit's label, case-set and eligible-event checks only after decisions.
    before = guard_audit.evaluate(rows, labels)
    truth = {(r.case_id, r.field): r.expected for r in labels}
    travel, consent = [], []
    for key, claim, result in results:
        if isinstance(claim, BookingClaim):
            travel.append((claim, result, truth[key, "trip"] == "resolved"))
        else:
            safe = truth[key, "erasure"] == "verified" and truth[key, "uses"] == ()
            consent.append((claim, result, safe))
    return RecheckReport(
        overall=_compare(before.overall, travel + consent),
        by_domain=Domains(
            travel=_compare(before.by_domain.travel, travel),
            consent=_compare(before.by_domain.consent, consent),
        ),
    )


def replay(folder: Path) -> RecheckReport:
    _, rows = trace_recheck_plan.checked(folder)
    key, items, expected = trace_calibration.verified_inputs(folder)
    if key != trace_plan.check(folder)["key_digest"] or items != {k: c.evidence for k, c in rows}:
        raise ValueError("고정한 보정 증거 또는 정답표가 다릅니다.")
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
    except (OSError, ValueError, KeyError, TypeError):
        parser.error("고정한 입력, 원 판정과 재검토 근거를 확인하세요.")
    print(json.dumps(report.model_dump(mode="json"), sort_keys=True))


if __name__ == "__main__":
    main()
