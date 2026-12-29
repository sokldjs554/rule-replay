"""Compare two fixed predictors once, after independent review. Never issue release evidence."""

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
from rule_replay.registry import splits
from rule_replay.registry.storage import append, events, get, put
from rule_replay.release.evidence import build_identity


def review(conn: Connection, directory: Path, *, score: bool = False) -> dict:
    """Status checks do not run either predictor. A committed score is immutable."""

    def read(name, model):
        return model.model_validate_json((directory / f"{name}.json").read_bytes())

    data = read("packet", packet.Packet)
    plan = data.plan
    if plan is None:
        raise ValueError("Expected a paired round")
    a, b = read("a", freeze.Sheet), read("b", freeze.Sheet)
    source = freeze.check_packet(conn, data, a.draft)
    key = digest([store.project_id(), "transition-round", plan.registration_key()])
    if get(conn, "transition-round", key)["packet"] != source:
        raise ValueError("Round not registered")
    freeze.validate_pair(data, a, b)
    agreement = freeze.agreement_report(data, a, b)
    notes = [
        read(f"clarify-{seat}", followup.Clarification)
        for seat in ("a", "b")
        if (directory / f"clarify-{seat}.json").exists()
    ]
    status = followup.status(a, b, notes)
    arbiter = None
    decisions = None
    if (directory / "decisions.json").exists():
        decisions = read("decisions", followup.Decisions)
        arbiter = freeze.Sheet(
            draft=a.draft,
            seat="arbiter",
            reviewer=decisions.reviewer,
            votes=followup.resolve(a, b, decisions),
        )
    stream = "paired/" + a.draft
    saved = events(conn, stream)
    binding = digest(
        [
            source,
            followup.fingerprint(a),
            followup.fingerprint(b),
            [followup.fingerprint(n) for n in notes],
            followup.fingerprint(decisions) if decisions else None,
        ]
    )
    if saved:
        report = get(conn, "paired-result", saved[0].object_id)
        if report["binding"] != binding:
            raise ValueError("Submitted review has changed")
    if not score:
        return {
            "review": status,
            "agreement": agreement,
            "scored": bool(saved),
            "decisions_received": decisions is not None,
            "release_evidence": False,
        }

    if saved:
        return report
    labels, disputes = freeze.reconcile(data, a, b, arbiter, clarifications=notes)

    docs = [store.read_document(conn, version) for version in ("v7", "v8")]
    if plan.predictor != transition_round.predictor_digest() or data.policies != [
        doc.model_dump(mode="json") for doc in docs
    ]:
        raise ValueError("Predictor or policy changed")
    groups = {
        s: [row.case for row in data.inputs if row.split == s] for s in ("calibration", "locked")
    }
    if (
        len(groups["calibration"]) != 15
        or len(groups["locked"]) != 25
        or len({row.case.family.strip() for row in data.inputs}) != 40
    ):
        raise ValueError("Unexpected cohort")
    reservation = splits.reserve(
        conn, splits.Reservation(cases=packet.batch(data.inputs).cases, check_id=data.check_id)
    )
    commit, code = build_identity()
    report = {
        "mode": plan.protocol,
        "release_evidence": False,
        "commit": commit,
        "code": code,
        "binding": binding,
        "reservation": reservation["id"],
        "disputes": disputes,
        "agreement": agreement,
    }
    for split, cases in groups.items():
        report[split] = score_split(cases, docs, labels, source)
    report_id = put(conn, "paired-result", report)
    append(conn, stream, 0, report_id, "compare")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument(
        "--score", action="store_true", help="Finalize both splits in one transaction"
    )
    args = parser.parse_args()
    try:
        with db.make_engine().begin() as conn:
            report = review(conn, args.directory, score=args.score)
    except (OSError, ValueError, HTTPException, SQLAlchemyError, UnsupportedSimulation):
        print("회차와 검토 파일, 미합의 항목, 정책 및 실행 버전을 확인하세요.")
        return 2
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
