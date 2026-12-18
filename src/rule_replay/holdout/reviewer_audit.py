"""Replay completed paired evaluations under each original reviewer's labels."""

import argparse
import json
from collections import Counter
from dataclasses import asdict
from pathlib import Path

from fastapi import HTTPException
from sqlalchemy import Connection
from sqlalchemy.exc import SQLAlchemyError

from rule_replay import db, store
from rule_replay.compare.sandbox import UnsupportedSimulation
from rule_replay.experiments.sensitivity import Effect, analyze_sensitivity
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


def _compare_labels(cases, docs, source, labels, a, b, disputed, final):
    """Keep each order paired across references without exposing its ID or outcome."""
    groups = {name: Counter() for name in ("final", "a", "b", "agreed", "disputed")}
    rows = []
    for case in cases:
        effects = {}
        # Reuse the registered scorer unchanged. The two policy outcomes fully
        # specify a reference here: every vote uses the same standard clause.
        scores = {}
        for name, votes in (("final", labels), ("a", a.votes), ("b", b.votes)):
            vote = votes[case.id]
            key = (vote.old, vote.new)
            if key not in scores:
                scores[key] = _counts(score_split([case], docs, votes, source))
            counts = scores[key]
            groups[name].update(counts)
            if name == "final":
                groups["disputed" if case.id in disputed else "agreed"].update(counts)
            effects[name] = counts["experiment_passed"] - counts["baseline_passed"]
        rows.append(Effect(case.family, effects["final"], effects["a"], effects["b"]))

    if dict(groups["final"]) != _counts(final):
        raise ValueError("Per-order replay differs from the completed split")
    summary = {name: dict(counts) if counts else None for name, counts in groups.items()}
    summary["sensitivity"] = asdict(analyze_sensitivity(tuple(rows)))
    return summary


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
        result[split] = _compare_labels(cases, docs, source, labels, a, b, disputed, final)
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
