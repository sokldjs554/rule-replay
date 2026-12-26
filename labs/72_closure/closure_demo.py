"""Preview only observation counts until --check loads the learner's code."""

import argparse
from contextlib import nullcontext
from dataclasses import astuple

from rule_replay.experiments import handoff_closure_trial as trial
from rule_replay.experiments.handoff_closure_inputs import Finding, Outcome, Summary
from rule_replay.experiments.reconcile_pg import local_postgres


def _reader(proof, calls):
    def read():
        calls.append(1)
        if len(calls) > 1:
            raise ValueError("한 사건에서 원장을 두 번 조회했습니다.")
        return proof

    return read


def check(batch, condition, resolve, summarize):
    rows = []
    for sample in batch.groups[condition]:
        expected, reads = trial.expected(condition, sample.scenario)
        calls = []

        actual = resolve(sample.history, _reader(sample.proof, calls))
        if not isinstance(actual, Finding) or actual != expected or len(calls) != reads:
            raise ValueError(
                f"{condition} / {sample.scenario} 기대 판정 {expected}, 조회 {reads}회"
            )
        rows.append(Outcome(sample.history.event.incident, sample.claimed, actual.status))
    result = summarize(batch.roster, tuple(rows))
    target = trial.totals(batch.orders)[condition]
    if (
        not isinstance(result, Summary)
        or result != target
        or any(type(n) is not int for n in astuple(result)[:6])
        or type(result.complete) is not bool
    ):
        raise ValueError(f"{condition} 집계 불일치. 기대값 {target}")
    decision = trial.review(batch, result)
    status = "block" if condition in ("reopened", "reported") else "hold"
    if decision.status != status or "approval" not in decision.reasons:
        raise ValueError("합성 심사 결과가 다릅니다.")
    return result, decision


def run(batches, grade):
    if grade:
        from closure import resolve_history, summarize_closures
    for batch in batches:
        print(batch.model, "기준 이관", len(batch.roster), "건")
        for condition, rows in batch.groups.items():
            print(
                condition,
                "보고 수신",
                sum(len(r.history.updates) for r in rows),
                "추가 저장이 반영된 사건",
                sum(r.late_writes for r in rows),
                "시스템 완료 표시",
                sum(r.claimed for r in rows),
            )
            if grade:
                summary, decision = check(batch, condition, resolve_history, summarize_closures)
                print("  판정", summary, "합성 심사", decision.status)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="직접 구현한 함수 검사")
    parser.add_argument("--postgres", action="store_true", help="일회용 PostgreSQL 17 사용")
    args = parser.parse_args()
    with local_postgres() if args.postgres else nullcontext() as pg:
        batches = trial.replay(pg)
    run(batches, args.check)


if __name__ == "__main__":
    main()
