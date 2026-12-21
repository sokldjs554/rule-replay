"""Synthetic practice inputs and an optional public CPU capture. No model required."""

import argparse
import json
from pathlib import Path

from decisions import compare_decisions, summarize_decisions

from rule_replay.experiments.comparison import compare_runs
from rule_replay.holdout import trace_key, traces
from rule_replay.holdout.trace_scoring import Trial

BASELINE = (
    Trial("B", "uses", (2, 9), (5, 9), (2, 5, 9, 12)),
    Trial("C", "erasure", "verified", None),
    Trial("A", "trip", "pending", "resolved"),
    Trial("B", "erasure", "unknown", "unknown"),
    Trial("C", "uses", (), (), (5,)),
)
CANDIDATE = (
    Trial("C", "uses", (), None, (5,)),
    Trial("B", "erasure", "unknown", "verified"),
    Trial("A", "trip", "pending", "unknown"),
    Trial("C", "erasure", "verified", "verified"),
    Trial("B", "uses", (2, 9), (2, 9, 12), (2, 5, 9, 12)),
)


def public_rows():
    data = json.loads(Path(__file__).with_name("public_pilot.json").read_bytes())
    items = traces.references()

    def rows(version):
        result = []
        for obs in data["observations"]:
            name = obs["name"]
            for field, expected in obs["rules"].items():
                actual = obs[version]["fields"][field]
                eligible = ()
                if field == "uses":
                    eligible = trace_key._eligible(items[name])
                    expected = tuple(expected)
                    actual = None if actual is None else tuple(actual)
                result.append(Trial(name, field, expected, actual, eligible))
        return tuple(result)

    return rows("v1"), rows("v2")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pilot", action="store_true")
    parser.add_argument("--compare", action="store_true")
    args = parser.parse_args()
    before, after = public_rows() if args.pilot else (BASELINE, CANDIDATE)
    print("공개 개발 예시 · 규칙 기준" if args.pilot else "가상 연습용 입력")
    print("실습 36 사례별 비교", compare_runs(before, after))
    if args.compare:
        for row in compare_decisions(before, after):
            print(row)
        print(summarize_decisions(before, after))
    else:
        for label, records in (("기존", before), ("후보", after)):
            print(label)
            for trial in records:
                print(trial)


if __name__ == "__main__":
    main()
