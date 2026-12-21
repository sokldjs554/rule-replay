"""Replay the public hybrid baseline or compare the lab 43 interpreter on the same spans."""

import argparse

from korean_claims import recover_claim

from rule_replay.audit.claim_recovery import compare, public_report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="직접 구현한 해석 함수와 비교")
    args = parser.parse_args()
    result = compare(public_report(), recover_claim if args.check else None)
    print(result.model_dump_json(indent=2))


if __name__ == "__main__":
    main()
