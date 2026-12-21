"""Prepare calibration rows only. Never send a label, split or ID to the predictor."""

import argparse
import json
from collections import Counter
from dataclasses import asdict
from importlib.resources import files
from pathlib import Path

from rule_replay.compare.consent_review import assess_erasure, invalid_uses
from rule_replay.compare.state import Snapshot, compare_state
from rule_replay.compare.travel import Goal
from rule_replay.compare.travel_review import classify_trip, fold_notices
from rule_replay.holdout import key_resolution, trace_key, trace_split, traces
from rule_replay.holdout.scoring import compare_fields, score
from rule_replay.holdout.trace_scoring import Trial, validate
from rule_replay.policy.document import digest


def predict(item: traces.Evidence) -> dict:
    """Existing rule-based baseline from labs 03, 30 and 31."""
    if isinstance(item, traces.Booking):
        goal = Goal.model_validate_json(
            files("rule_replay").joinpath("data/travel_goal.json").read_bytes()
        )
        delta = compare_state(
            Snapshot("trip", {}, effects=goal.effects),
            Snapshot("trip", {}, effects=item.effects),
        )
        return {"trip": classify_trip(delta, fold_notices(item.notices))}
    return {"uses": invalid_uses(item.events), "erasure": assess_erasure(item.proof)}


def verified_inputs(folder: Path) -> tuple[str, dict[str, traces.Evidence], dict]:
    """Check the full sealed source. Filter before prediction and return only calibration."""
    source, draft = trace_split.checked(folder)
    batch = trace_key.Batch("private", source, {c.id: c.evidence for c in draft.candidates})
    ballots = (folder / "trace-key-a.json", folder / "trace-key-b.json")
    audit = folder / "key-audit"
    decisions = audit / "trace-key-rulings.json"
    key = key_resolution.verified(batch, ballots, audit, decisions if decisions.exists() else None)
    selected = {c.id: c.evidence for c in draft.candidates if c.split == "calibration"}
    expected = {
        (r["case_id"], r["field"]): r["value"] for r in key["cells"] if r["case_id"] in selected
    }
    return digest(key), selected, expected


def prepare(folder: Path) -> tuple[Trial, ...]:
    """Rebuild the reviewed calibration set, then run only the rules baseline."""
    _, selected, expected = verified_inputs(folder)
    rows = []
    for case_id, item in sorted(selected.items()):
        predictions = predict(item)
        fields = ("trip",) if isinstance(item, traces.Booking) else ("erasure", "uses")
        if set(predictions) != set(fields):
            raise ValueError("예측 항목 구성이 다릅니다.")
        for field in fields:
            answer = expected.pop((case_id, field))
            eligible = ()
            if field == "uses":
                answer = tuple(answer)
                eligible = trace_key._eligible(item)
            rows.append(Trial(case_id, field, answer, predictions[field], eligible))
    if expected:
        raise ValueError("사용하지 않은 정답이 있습니다.")
    trials = tuple(rows)
    validate(trials)
    return trials


def report(rows: tuple[Trial, ...]) -> dict:
    """Keep all IDs, labels, prediction values and event numbers out of stdout."""
    findings = compare_fields(rows)
    by_field = {}
    for field in ("trip", "uses", "erasure"):
        items = [f for f in findings if f.field == field]
        by_field[field] = {
            "total": len(items),
            "matched": sum(f.status == "match" for f in items),
            "unavailable": sum(f.status == "unavailable" for f in items),
            "unsafe": sum(f.unsafe for f in items),
        }
    return {
        "baseline": "rules-v1",
        "summary": asdict(score(rows)),
        "by_field": by_field,
        "expected_uses": sum(len(r.expected) for r in rows if r.field == "uses"),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--draft", type=Path, required=True)
    parser.add_argument(
        "--score", action="store_true", help="Include aggregate calibration counts"
    )
    args = parser.parse_args()
    try:
        rows = prepare(args.draft)
    except (OSError, ValueError, KeyError):
        parser.error("고정 분할, 검토 응답, 조정 기록과 확정 정답표를 확인하세요.")
    data = dict(
        split="calibration",
        cases=len({r.case_id for r in rows}),
        fields=Counter(r.field for r in rows),
        release_evidence=False,
    )
    if args.score:
        data.update(report(rows))
    print(json.dumps(data, sort_keys=True))


if __name__ == "__main__":
    main()
