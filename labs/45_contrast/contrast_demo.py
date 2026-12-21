"""Inspect the public capture offline. Only --check runs the submitted functions."""

import argparse
import json
from dataclasses import asdict

from contrast import assess_contrast, classify_attempt

from rule_replay.experiments.contrast_inputs import BUCKETS, capture


def main():
    data = capture()
    records = {r.case: r for r in data.rows}
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=sorted(records))
    parser.add_argument("--check", action="store_true", help="두 함수와 함께 실행")
    args = parser.parse_args()
    result = {}
    for key, record in records.items():
        if args.case and key != args.case:
            continue
        row = record.contrast()
        attempts = (row.initial, row.control, row.gap, row.errors)
        item = {
            "status": {a.kind: a.status for a in attempts},
            "served": {a.kind: a.after.served for a in attempts},
        }
        if args.case:
            item["record"] = record.model_dump(mode="json")
        if args.check:
            item["outcomes"] = {a.kind: classify_attempt(a) for a in attempts}
            item["audit"] = asdict(assess_contrast(row))
        result[key] = item
    print(
        json.dumps(
            dict(
                digest=data.digest,
                archive=data.archive,
                release_evidence=False,
                buckets=BUCKETS,
                cases=result,
            ),
            indent=2,
            allow_nan=False,
        )
    )


if __name__ == "__main__":
    main()
