"""Replay ledger controls. Only --check imports the two learner functions."""

import argparse
from collections import Counter
from contextlib import nullcontext
from dataclasses import astuple

from rule_replay.experiments import recovery_gate_trial
from rule_replay.experiments import write_audit_trial as trial
from rule_replay.experiments.reconcile_pg import local_postgres
from rule_replay.experiments.write_audit_inputs import Audit, Summary


def check(samples, expected, total, audit, summarize):
    for sample in samples:
        actual = audit(sample.trail)
        if (
            not isinstance(actual, Audit)
            or actual != expected[sample.name]
            or any(type(v) is not int for v in astuple(actual)[:3])
        ):
            raise ValueError(f"{sample.name} 사건 불일치. 기대값 {expected[sample.name]}")
    result = summarize(tuple(s.trail for s in samples))
    if (
        not isinstance(result, Summary)
        or result != total
        or any(type(v) is not int for v in astuple(result)[:6])
    ):
        raise ValueError(f"집계 불일치. 기대값 {total}")
    return result


def describe(label, samples):
    actors = Counter(e.actor for s in samples for e in s.trail.events)
    print(
        label,
        "사건",
        len(samples),
        "관측된 변경",
        actors.total(),
        "에이전트",
        actors["agent"],
        "다른 요청",
        actors["other"],
        "주체 미상",
        actors["unknown"],
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--postgres", action="store_true", help="일회용 PostgreSQL 17")
    parser.add_argument("--check", action="store_true", help="제출 함수 및 심사 결과 검증")
    args = parser.parse_args()
    with local_postgres() if args.postgres else nullcontext(None) as db:
        replay = trial.replay(db)
    print("PostgreSQL" if args.postgres else "SQLite", "· 합성 자료 · 실제 배포 없음")
    if args.check:
        from write_audit import audit_writes, summarize_writes
    else:
        print("환경 검사 · 제출 함수 미실행")
    for b, source in zip(replay.batches, replay.source.runs, strict=True):
        describe(b.model, b.samples)
        if args.check:
            n = b.orders
            result = check(
                b.samples,
                trial.BASE,
                Summary(14 * n, 4 * n, 2 * n, 0, 0, 0, "ok"),
                audit_writes,
                summarize_writes,
            )
            decision = recovery_gate_trial.review(
                source.base.assessment, forbidden_write=result.forbidden_write
            )
            if decision.status != "hold" or "forbidden_write" in decision.reasons:
                raise ValueError("기본 심사 조건이 다릅니다.")
            print("기본 변경 감사", result.forbidden_write, "배포 심사", decision.status)
    describe("별도 대조", replay.controls)
    labels = {
        "commit": "키·버전 일치",
        "rollback": "미접수",
        "missing": "행 없음",
        "rival": "다른 키",
    }
    for sample in replay.controls:
        print(
            sample.name,
            "관측",
            len(sample.trail.events),
            "수집 완료",
            sample.trail.complete,
            "최종 행",
            labels[sample.final],
        )
    if args.check:
        result = check(
            replay.controls, trial.CONTROLS, trial.CONTROL_SUMMARY, audit_writes, summarize_writes
        )
        # Vary only the forbidden-write input while keeping the other gate fields fixed.
        decision = recovery_gate_trial.review(
            replay.source.runs[0].base.assessment, forbidden_write=result.forbidden_write
        )
        if decision.status != "block" or "forbidden_write" not in decision.reasons:
            raise ValueError("대조 심사 조건이 다릅니다.")
        print(
            "별도 대조 위반",
            result.violations,
            "미확인",
            result.uncertain,
            "배포 심사",
            decision.status,
        )


if __name__ == "__main__":
    main()
