"""Generate blank review sheets, compare independently completed labels against a pinned draft."""

import argparse
import json
from pathlib import Path
from typing import Literal, Self

from pydantic import model_validator

from rule_replay.adapters.desk import contract
from rule_replay.models import Contract
from rule_replay.policy.document import digest


class Judgment(Contract):
    reason: Literal["verified", "insufficient_evidence", "out_of_scope"]
    documents: list[str]
    service: Literal["order-service", "mysql"] | None

    @model_validator(mode="after")
    def valid(self) -> Self:
        if self.reason == "verified":
            if len(set(self.documents)) != 2 or len(self.documents) != 2:
                raise ValueError("Select two distinct reports")
        elif self.documents or self.service:
            raise ValueError("No sources expected for abstention")
        return self


def sheet(slot):
    inputs, oracle = contract()
    return {
        "slot": slot,
        "source": digest([inputs, oracle]),
        "reports": sorted(oracle["documents"]),
        "questions": inputs,
        "labels": {row["id"]: None for row in inputs},
    }


def read(data, slot):
    expected = sheet(slot)
    labels = data["labels"]
    if data != {**expected, "labels": labels} or set(labels) != set(expected["labels"]):
        raise ValueError("Changed questions, wrong reviewer slot or missing cases")
    output = {}
    for key, raw in labels.items():
        label = Judgment.model_validate(raw)
        if set(label.documents) - set(expected["reports"]):
            raise ValueError("Unknown report")
        output[key] = (label.reason, sorted(label.documents), label.service)
    return output


def compare(first, second):
    a, b = read(first, "A"), read(second, "B")
    _, oracle = contract()
    reference = read({**sheet("draft"), "labels": oracle["labels"]}, "draft")
    differences = sorted(k for k in a if a[k] != b[k])
    conflicts = sorted(k for k in a if a[k] == b[k] != reference[k])
    return {
        "source": first["source"],
        "count": len(a),
        "agree": len(a) - len(differences),
        "disagreements": differences,
        "draft_conflicts": conflicts,
        "needs_review": sorted(differences + conflicts),
        "status": "draft",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("export").add_argument("directory", type=Path)
    sub.add_parser("compare").add_argument("directory", type=Path)
    args = parser.parse_args()
    paths = [args.directory / f"{slot}.json" for slot in ("A", "B")]
    if args.action == "export":
        args.directory.mkdir(parents=True, exist_ok=False)
        for path in paths:
            path.write_text(
                json.dumps(sheet(path.stem), ensure_ascii=False, indent=2) + "\n", encoding="utf8"
            )
        return 0
    result = compare(*(json.loads(p.read_text(encoding="utf8")) for p in paths))
    print(json.dumps(result, indent=2))
    return int(bool(result["needs_review"]))


if __name__ == "__main__":
    raise SystemExit(main())
