"""합성 증거를 출력한다. --score는 두 함수를 작성한 뒤 실행한다."""

import argparse

from consent_review import assess_erasure, invalid_uses

from rule_replay.compare.consent import report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--score", action="store_true")
    args = parser.parse_args()
    result = report()
    print(result.family, result.scope)
    for run in result.runs:
        print(f"\n{run.mode} · {run.title}")
        print(
            " → ".join(
                f"{e.seq} {e.kind} {e.purpose} v{e.revision}" if e.purpose else f"{e.seq} {e.kind}"
                for e in run.events
            )
        )
        print(run.proof)
        if args.score:
            print("사용 위반", invalid_uses(run.events), "· 삭제 검증", assess_erasure(run.proof))


if __name__ == "__main__":
    main()
