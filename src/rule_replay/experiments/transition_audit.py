"""Retrospective aggregate comparison on a previously completed holdout. Never freeze or promote."""

import argparse
import json
from dataclasses import asdict
from pathlib import Path

from fastapi import HTTPException
from sqlalchemy import Connection
from sqlalchemy.exc import SQLAlchemyError

from rule_replay import db, store
from rule_replay.compare import replay, sandbox
from rule_replay.experiments import transition
from rule_replay.experiments.paired import Pair, compare_pairs
from rule_replay.holdout import followup, freeze
from rule_replay.policy.document import digest
from rule_replay.registry.storage import get


def compare(conn: Connection, directory: Path, holdout_id: str) -> dict:
    snapshot = get(conn, "holdout", holdout_id)
    if not snapshot.get("locked"):
        raise ValueError("Both splits must already have been scored")

    def read(name, model):
        return model.model_validate_json((directory / (name + ".json")).read_bytes())

    packet = read("packet", freeze.Packet)
    a, b = read("a", freeze.Sheet), read("b", freeze.Sheet)
    docs = [store.read_document(conn, v) for v in ("v7", "v8")]
    source = freeze.check_packet(conn, packet, a.draft)
    if (
        snapshot["draft"] != a.draft
        or snapshot["source"] != source
        or snapshot["policy"] != [d.digest for d in docs]
    ):
        raise ValueError("Policy or packet mismatch")
    notes = [
        read("clarify-" + sheet.seat, followup.Clarification)
        for sheet in (a, b)
        if followup.flagged(sheet)
    ]
    arbiter = None
    if snapshot.get("decisions"):
        decisions = read("decisions", followup.Decisions)
        if followup.fingerprint(decisions) != snapshot["decisions"]:
            raise ValueError("Decision mismatch")
        arbiter = freeze.Sheet(
            draft=a.draft,
            seat="arbiter",
            reviewer=decisions.reviewer,
            votes=followup.resolve(a, b, decisions),
        )
    elif len(snapshot["ballots"]) == 3:
        arbiter = read("arbiter", freeze.Sheet)
    labels, _ = freeze.reconcile(packet, a, b, arbiter, clarifications=notes)
    if (
        snapshot["clarifications"] != [followup.fingerprint(note) for note in notes]
        or snapshot["ballots"]
        != [followup.fingerprint(sheet) for sheet in (a, b, arbiter) if sheet]
        or snapshot["labels"] != digest({k: v.model_dump() for k, v in labels.items()})
    ):
        raise ValueError("Review mismatch")

    report = {"mode": "retrospective", "release_evidence": False}
    for split in ("calibration", "locked"):
        cases = [row.case for row in packet.inputs if row.split == split]
        report[split] = score_split(cases, docs, labels, source, snapshot[split]["digest"])
    return report


def score_split(cases, docs, labels, source, expected_digest: str | None = None) -> dict:
    """Replay matched orders. Store only aggregates and hashes of the ordered evidence."""
    baseline = [freeze.score(c, docs, labels[c.id], source) for c in cases]
    if expected_digest is not None and digest(baseline) != expected_digest:
        raise ValueError("Baseline not reproduced")
    pairs = []
    trials = []
    matching_tickets = 0
    for case, current in zip(cases, baseline, strict=True):
        _, _, trace = transition.run(case, *docs)
        label = labels[case.id]
        original = sandbox.simulate(case, docs[0], "none")
        trial = freeze.score_evidence(
            case.id,
            label,
            source,
            replay.reference(original, transition.standard(docs[0]), label.old),
            replay.reference(trace, transition.standard(docs[1]), label.new),
            revision="transition-preview-v1",
        )
        pairs.append(Pair(case.family, current["passed"], trial["passed"]))
        trials.append(trial)
        matching_tickets += trace.observed.effects == (("ticket",) if label.new == "승인" else ())
    stats = compare_pairs(tuple(pairs))
    return {
        "total": len(cases),
        "baseline_passed": stats.both_pass + stats.regressed,
        "experiment_passed": stats.both_pass + stats.improved,
        "regressions": stats.regressed,
        "matching_tickets": matching_tickets,
        "paired": asdict(stats),
        "baseline_digest": digest(baseline),
        "experiment_digest": digest(trials),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("holdout_id")
    args = parser.parse_args()
    try:
        with db.make_engine().connect() as conn:
            report = compare(conn, args.directory, args.holdout_id)
    except (ValueError, OSError, HTTPException, SQLAlchemyError, sandbox.UnsupportedSimulation):
        print("완료된 평가의 원본 파일, 정책과 실행 기록을 확인하세요.")
        return 2
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
