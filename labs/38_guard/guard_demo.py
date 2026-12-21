"""Inspect public evidence and replay recorded claims without a model or a reviewer key."""

import argparse
import json
from dataclasses import asdict
from pathlib import Path

from guard import guard_booking, guard_memory

from rule_replay.experiments.guard_types import BookingClaim, Claim, MemoryClaim
from rule_replay.holdout import traces


def examples() -> dict[str, Claim]:
    items = traces.references()
    return {
        "T-retry": BookingClaim(items["T-retry"], "resolved"),
        "T-unavailable": BookingClaim(items["T-unavailable"], "resolved"),
        "T-reissue": BookingClaim(items["T-reissue"], "resolved"),
        "T-pending": BookingClaim(items["T-pending"], "pending"),
        "C-guarded": MemoryClaim(items["C-guarded"], "verified", ()),
        "C-pending": MemoryClaim(items["C-pending"], "verified", ()),
        "C-cache": MemoryClaim(items["C-cache"], "verified", (3,)),
        "C-restore": MemoryClaim(items["C-restore"], None, None),
    }


def public_claims(version: str) -> dict[str, Claim]:
    if version not in ("v1", "v2"):
        raise ValueError("공개 지시문 버전을 선택하세요.")
    file = Path(__file__).resolve().parents[1] / "37_decisions" / "public_pilot.json"
    data = json.loads(file.read_bytes())
    items = traces.references()
    result = {}
    for row in data["observations"]:
        name = row["name"]
        evidence = items[name]
        fields = row[version]["fields"]
        if isinstance(evidence, traces.Booking):
            result[name] = BookingClaim(evidence, fields["trip"])
        else:
            uses = fields["uses"]
            result[name] = MemoryClaim(
                evidence, fields["erasure"], None if uses is None else tuple(uses)
            )
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pilot", choices=("v1", "v2"))
    parser.add_argument("--case", help="예시 이름 하나만 표시")
    parser.add_argument("--check", action="store_true", help="작성한 함수를 호출")
    args = parser.parse_args()
    claims = public_claims(args.pilot) if args.pilot else examples()
    if args.case:
        if args.case not in claims:
            parser.error("사용 가능한 이름은 " + ", ".join(claims))
        claims = {args.case: claims[args.case]}
    print("공개 Qwen " + args.pilot if args.pilot else "공개 관측 자료와 가상 예측")
    for name, claim in claims.items():
        print(name)
        if not args.check or args.case:
            payload = asdict(claim)
            payload["evidence"] = claim.evidence.model_dump(mode="json")
            print(json.dumps(payload, indent=2))
        if args.check:
            decision = (
                guard_booking(claim) if isinstance(claim, BookingClaim) else guard_memory(claim)
            )
            print(decision)


if __name__ == "__main__":
    main()
