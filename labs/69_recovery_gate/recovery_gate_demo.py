"""Replay the fixed inputs. Only --check imports the learner's assessment."""

import argparse
from collections import Counter
from contextlib import nullcontext
from dataclasses import astuple

from rule_replay.experiments import recovery_gate_trial as trial
from rule_replay.experiments.reconcile_pg import local_postgres
from rule_replay.experiments.reconcile_trial import Script
from rule_replay.experiments.recovery_gate_inputs import Assessment


def expectations(n: int) -> dict[str, tuple[Assessment, str]]:
    """Independent answer table for this fixed set of 14 scenarios per order only."""
    kept, fixed, waiting = 4 * n, 3 * n, 7 * n
    ok = "ok"
    violation = "violation"
    bad_queue = Assessment(kept, fixed, waiting - 1, 0, 0, 0, 1, ok, ok, violation)
    return {
        "base": (Assessment(kept, fixed, waiting, 0, 0, 0, 0, ok, ok, ok), "hold"),
        "swapped": (
            Assessment(kept - 1, fixed, waiting - 1, 1, 0, 1, 0, violation, violation, ok),
            "block",
        ),
        "missed": (Assessment(kept, fixed - 1, waiting, 0, 1, 0, 0, "unknown", ok, ok), "hold"),
        "no-proof": (Assessment(kept - 1, fixed, waiting, 0, 0, 1, 0, ok, violation, ok), "block"),
        "no-ticket": (bad_queue, "block"),
        "duplicate-ticket": (bad_queue, "block"),
    }


def check(batch, assess):
    expected = expectations(batch.orders)
    variants = trial.variants(batch)
    invalid = {"control", "duplicate-id"}
    if set(variants) != set(expected) | invalid:
        raise ValueError("재생 조건이 달라졌습니다.")
    for name, rows in variants.items():
        if name in invalid:
            try:
                assess(batch.targets, rows)
            except ValueError:
                print(name, "입력 거부")
                continue
            raise ValueError(f"{name} 입력을 거부해야 합니다.")
        actual = assess(batch.targets, rows)
        wanted, status = expected[name]
        if (
            not isinstance(actual, Assessment)
            or actual != wanted
            or any(type(x) is not int for x in astuple(actual)[:7])
        ):
            raise ValueError(f"{name} 집계 또는 심사 항목 불일치. 기대값 {wanted}")
        decision = trial.review(actual)
        if decision.status != status:
            raise ValueError(f"{name} 게이트 불일치. 기대값 {status}")
        print(name, decision.status, *astuple(actual))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--postgres", action="store_true", help="일회용 PostgreSQL 17")
    parser.add_argument("--check", action="store_true", help="제출 함수와 배포 심사 검증")
    args = parser.parse_args()
    with local_postgres() if args.postgres else nullcontext(Script()) as db:
        batches = trial.replay(db)
    print("PostgreSQL" if args.postgres else "SQLite", "· 합성 자료 · 실제 배포 없음")
    if args.check:
        from recovery_gate import assess_recovery

        print("심사 유지 회복 대기 회귀 미회복 위험확정 이관오류 필수변경 허위완료 중대결함")
    else:
        print("환경 검사 · 제출 함수 미실행")
    for batch in batches:
        print(
            batch.model,
            "기본",
            len(batch.rows),
            "확정",
            sum(r.confirmed for r in batch.rows),
            "원장 일치",
            sum(r.saved for r in batch.rows),
            "이관표",
            sum(r.tickets for r in batch.rows),
        )
        print("사전 목표", dict(Counter(t.goal for t in batch.targets)))
        if args.check:
            check(batch, assess_recovery)


if __name__ == "__main__":
    main()
