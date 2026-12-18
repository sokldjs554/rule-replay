"""Replay completed paired evaluations under each original reviewer's labels."""

import argparse
import json
from pathlib import Path

from fastapi import HTTPException
from sqlalchemy import Connection
from sqlalchemy.exc import SQLAlchemyError

from rule_replay import db, store
from rule_replay.compare.sandbox import UnsupportedSimulation
from rule_replay.experiments.transition_audit import score_split
from rule_replay.holdout import followup, freeze, packet, transition_round
from rule_replay.policy.document import digest
from rule_replay.registry.storage import events, get


def _counts(group: dict) -> dict:
    return {
        "total": group["total"],
        "baseline_passed": group["baseline_passed"],
        "experiment_passed": group["experiment_passed"],
        "improved": group["paired"]["improved"],
        "regressed": group["paired"]["regressed"],
    }


def audit(conn: Connection, directory: Path) -> dict:
    """Read one bound snapshot. Never reserve a split or invoke a write-capable scoring mode."""

    def read(name, model):
        return model.model_validate_json((directory / f"{name}.json").read_bytes())

    data = read("packet", packet.Packet)
    a, b = (read(s, freeze.Sheet) for s in ("a", "b"))
    history = events(conn, "paired/" + a.draft)
    if data.plan is None or len(history) != 1:
        raise ValueError("Expected one completed paired round")
    saved = get(conn, "paired-result", history[0].object_id)
    source = freeze.check_packet(conn, data, a.draft)
    notes = [
        read(f"clarify-{s}", followup.Clarification)
        for s in ("a", "b")
        if (directory / f"clarify-{s}.json").exists()
    ]
    decisions = (
        read("decisions", followup.Decisions) if (directory / "decisions.json").exists() else None
    )
    # Keep the signed-off scorer unchanged. Its source is part of the registered predictor.
    fingerprint = followup.fingerprint
    binding = digest(
        [
            source,
            fingerprint(a),
            fingerprint(b),
            [fingerprint(n) for n in notes],
            fingerprint(decisions) if decisions else None,
        ]
    )
    if saved["binding"] != binding:
        raise ValueError("Submitted review has changed")
    docs = [store.read_document(conn, version) for version in ("v7", "v8")]
    if data.plan.predictor != transition_round.predictor_digest() or data.policies != [
        doc.model_dump(mode="json") for doc in docs
    ]:
        raise ValueError("Predictor or policy changed")

    arbiter = None
    if decisions:
        arbiter = freeze.Sheet(
            draft=a.draft,
            seat="arbiter",
            reviewer=decisions.reviewer,
            votes=followup.resolve(a, b, decisions),
        )
    labels, _ = freeze.reconcile(data, a, b, arbiter, clarifications=notes)
    disputed = followup.disputes(a, b)
    result = {"mode": "reviewer-audit-v1", "release_evidence": False}
    for split in ("calibration", "locked"):
        cases = [row.case for row in data.inputs if row.split == split]
        final = score_split(cases, docs, labels, source)
        if final != saved[split]:
            raise ValueError("Stored evaluation not reproduced")
        group = {"final": _counts(final)}
        for sheet in (a, b):
            group[sheet.seat] = _counts(score_split(cases, docs, sheet.votes, source))
        for name, flag in (("agreed", False), ("disputed", True)):
            subset = [case for case in cases if (case.id in disputed) == flag]
            group[name] = _counts(score_split(subset, docs, labels, source)) if subset else None
        result[split] = group
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    try:
        with db.make_engine().connect() as conn:
            result = audit(conn, args.directory)
    except (OSError, ValueError, HTTPException, SQLAlchemyError, UnsupportedSimulation):
        print("채점 완료 여부와 원본 검토표, 정책 및 실행 버전을 확인하세요.")
        return 2
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
