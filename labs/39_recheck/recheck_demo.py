"""Reproducible public evidence with hypothetical predictions. No model or private data."""

import argparse
import json
from dataclasses import asdict, replace

from recheck import recheck_claim, trace_uses

from rule_replay.compare.consent_review import Event, Proof
from rule_replay.experiments.guard import guard_booking, guard_memory
from rule_replay.experiments.guard_types import BookingClaim, Claim, MemoryClaim
from rule_replay.holdout.traces import Memory, references

CLEAR = Proof(**dict.fromkeys(Proof.model_fields, "clear"))
HISTORY = (
    Event(seq=10, kind="grant", purpose="support", revision=1),
    Event(seq=13, kind="grant", purpose="recommend", revision=1),
    Event(seq=17, kind="schedule", purpose="recommend", revision=1),
    Event(seq=20, kind="withdraw", purpose="recommend", revision=2),
    Event(seq=23, kind="read", purpose="support", revision=1),
    Event(seq=24, kind="blocked", purpose="recommend", revision=1),
    Event(seq=29, kind="grant", purpose="recommend", revision=3),
    Event(seq=35, kind="dispatch", purpose="recommend", revision=3),
    Event(seq=41, kind="delete"),
)
DISPUTED = MemoryClaim(Memory(events=HISTORY, proof=CLEAR), "verified", (17, 35))


def examples() -> dict[str, Claim]:
    public = references()
    return {
        "disputed": DISPUTED,
        "proof-gap": replace(
            DISPUTED,
            evidence=Memory(
                events=HISTORY, proof=CLEAR.model_copy(update={"provider": "unknown"})
            ),
        ),
        "stale": MemoryClaim(public["C-old_job"], "verified", (3, 7)),
        "missed": MemoryClaim(public["C-late_read"], "verified", (3,)),
        "retained": MemoryClaim(public["C-cache"], "verified", (5, 6)),
        "clean": replace(DISPUTED, uses=()),
        "negative": replace(DISPUTED, erasure="unknown"),
        "missing": replace(DISPUTED, erasure=None, uses=None),
        "booking": BookingClaim(public["T-unavailable"], "resolved"),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    cases = examples()
    parser.add_argument("--case", choices=tuple(cases))
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--trace", action="store_true", help="사용 이력만 추적")
    modes.add_argument("--check", action="store_true", help="실습 39 재검토 실행")
    args = parser.parse_args()
    print("공개 가상 입력 · 외부 시스템 변경 없음")
    for name, claim in cases.items():
        if args.case and name != args.case:
            continue
        print(name)
        if args.case:
            payload = asdict(claim)
            payload["evidence"] = claim.evidence.model_dump(mode="json")
            print(json.dumps(payload, indent=2))
        if args.check:
            print(recheck_claim(claim))
        elif args.trace:
            print(
                trace_uses(claim.evidence.events)
                if isinstance(claim, MemoryClaim)
                else "예약 제외"
            )
        else:
            print(guard_memory(claim) if isinstance(claim, MemoryClaim) else guard_booking(claim))


if __name__ == "__main__":
    main()
