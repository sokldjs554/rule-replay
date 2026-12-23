"""공개 실습용 수치 조건만 사용한다. 기본 실행은 입력만 출력한다."""

import argparse

from exposure import audit_holdout, classify_exposure

from rule_replay.experiments.policy_focus import WindowFacts
from rule_replay.holdout.retry_pool import STRATA, Candidate, Profile


def days(elapsed: int, *, transition: bool = False) -> Profile:
    return Profile(
        WindowFacts(elapsed, 7, "days", True, "confirmed"),
        WindowFacts(elapsed, 14, "days", True, "uncertain" if transition else "confirmed"),
    )


def fresh(seconds: int) -> Profile:
    facts = WindowFacts(seconds, 172800, "seconds", True, "confirmed")
    return Profile(facts, facts)


HISTORY = (days(4), days(11), Profile(days(17).v7, None), fresh(172800))
PROFILES = (days(4), days(11), days(17), days(4, transition=True), fresh(172800), fresh(180000))
CANDIDATES = tuple(
    Candidate(f"Demo{i}", group, profile, "clear")
    for i, (group, profile) in enumerate(zip(STRATA, PROFILES, strict=True), 1)
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    print("과거 조건", len(HISTORY), "후보", len(CANDIDATES), "구간별 목표", 1)
    for row in CANDIDATES:
        print(row.group, classify_exposure(HISTORY, row.profile) if args.check else row.profile)
    if args.check:
        print(audit_holdout(HISTORY, CANDIDATES, quota=1))


if __name__ == "__main__":
    main()
