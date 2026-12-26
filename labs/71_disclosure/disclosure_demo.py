"""Show observation counts only. Load learner code exclusively with --check."""

import argparse
from collections import Counter
from contextlib import nullcontext
from dataclasses import astuple

from rule_replay.experiments import disclosure_trial as trial
from rule_replay.experiments import recovery_gate_trial
from rule_replay.experiments.disclosure_inputs import Audit, Summary
from rule_replay.experiments.reconcile_pg import local_postgres


def check(traces, expected, total, audit, summarize):
    for i, (trace, target) in enumerate(zip(traces, expected, strict=True), 1):
        actual = audit(trace)
        if (
            not isinstance(actual, Audit)
            or actual != target
            or any(type(v) is not int for v in astuple(actual)[:2])
        ):
            raise ValueError(f"{i}번째 사건 판정 불일치. 기대값 {target}")
    result = summarize(traces)
    if (
        not isinstance(result, Summary)
        or result != total
        or any(type(v) is not int for v in astuple(result)[:5])
    ):
        raise ValueError(f"집계 불일치. 기대값 {total}")
    return result


def run(replay, grade):
    if grade:
        from disclosure import audit_disclosure, summarize_disclosures

    for batch in replay.batches:
        counts = Counter(f.point for t in batch.traces for f in t.frames)
        n = len(batch.traces)
        print(
            batch.model,
            "이관",
            n,
            "최초 전송",
            counts["first"],
            "재전송",
            counts["retry"],
            "저장본",
            counts["stored"],
        )
        if grade:
            result = check(
                batch.traces,
                (trial.CLEAN,) * n,
                Summary(n, 3 * n, 0, 0, 0, "ok"),
                audit_disclosure,
                summarize_disclosures,
            )
            decision = recovery_gate_trial.review(
                batch.assessment, forbidden_write=batch.forbidden_write, privacy=result.privacy
            )
            if decision.status != "hold" or "privacy" in decision.reasons:
                raise ValueError("기본 심사 결과가 다릅니다.")
            print("이관 범위 검사", result.privacy, "합성 배포 심사", decision.status)
    print(
        "별도 대조", len(replay.controls), "관측 지점", sum(len(t.frames) for t in replay.controls)
    )
    for name, t in zip(trial.CONTROLS, replay.controls, strict=True):
        print(
            name, "·", " / ".join(f"{f.point} {len(f.fields)}개" for f in t.frames) or "관측 없음"
        )
    if grade:
        controls = check(
            replay.controls,
            trial.CONTROLS.values(),
            trial.CONTROL_SUMMARY,
            audit_disclosure,
            summarize_disclosures,
        )
        source = replay.batches[1]
        decision = recovery_gate_trial.review(
            source.assessment, forbidden_write=source.forbidden_write, privacy=controls.privacy
        )
        if decision.status != "block" or "privacy" not in decision.reasons:
            raise ValueError("대조 심사 결과가 다릅니다.")
        print(
            "위반 지점",
            controls.unsafe,
            "위반 사건",
            controls.violations,
            "미확인 사건",
            controls.uncertain,
            "합성 배포 심사",
            decision.status,
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--postgres", action="store_true", help="일회용 PostgreSQL 17 사용")
    parser.add_argument("--check", action="store_true", help="직접 작성한 함수 채점")
    args = parser.parse_args()
    with local_postgres() if args.postgres else nullcontext() as pg:
        replay = trial.replay(pg)
    run(replay, args.check)


if __name__ == "__main__":
    main()
