"""Freeze an offline review. Never accept client-supplied evaluation results."""

import argparse
import json
from pathlib import Path
from typing import Literal

from fastapi import HTTPException
from pydantic import Field, ValidationError

from rule_replay import db, store
from rule_replay.compare import replay, sandbox
from rule_replay.holdout import followup
from rule_replay.holdout.packet import Packet, batch
from rule_replay.models import Contract, Key, Outcome
from rule_replay.policy.document import digest
from rule_replay.registry import splits
from rule_replay.registry.storage import Hash, append, get, put
from rule_replay.release.evidence import build_identity, inspect
from rule_replay.reviews.metrics import by_version


class Vote(Contract):
    old: Outcome
    new: Outcome
    clause: Literal["standard"]
    neighbor: followup.Relation
    basis: str = Field(min_length=5, max_length=300, pattern=r"\S")


class Reviewer(Contract):
    draft: Hash
    seat: Literal["a", "b", "arbiter"]
    reviewer: Key


class Sheet(Reviewer):
    votes: dict[Key, Vote]


class PartialSheet(Reviewer):
    votes: dict[Key, Vote | None]


def validate_pair(
    packet: Packet, a: Sheet | PartialSheet, b: Sheet | PartialSheet, arbiter: Sheet | None = None
):
    ids = {x.case.id for x in packet.inputs}
    sheets = [a, b] + ([arbiter] if arbiter else [])
    if len({x.reviewer.casefold() for x in sheets}) != len(sheets):
        raise ValueError("Reviewers must be distinct")
    if any(
        s.seat != slot or s.draft != a.draft
        for s, slot in zip(sheets, ["a", "b", "arbiter"], strict=False)
    ):
        raise ValueError("Incorrect draft or reviewer seat")
    if set(a.votes) != ids or set(b.votes) != ids:
        raise ValueError("Both ballots must cover the entire packet")
    return ids


def reconcile(packet: Packet, a: Sheet, b: Sheet, arbiter: Sheet | None, *, clarifications=()):
    ids = validate_pair(packet, a, b, arbiter)
    review = followup.status(a, b, clarifications)
    if review["blocked_pairs"]:
        raise ValueError(
            f"Review on hold (related or uncertain). {review['blocked_pairs']} pairs, "
            f"{review['possible_duplicates']} possible duplicates, "
            f"{review['insufficient_evidence']} with insufficient evidence. "
            "No reviewer is marked incorrect."
        )
    labels = {}
    disputes = set()
    for key in ids:
        left, right = a.votes[key], b.votes[key]
        if (left.old, left.new) != (right.old, right.new):
            disputes.add(key)
        else:
            labels[key] = left.model_copy(update={"neighbor": "independent"})
    if disputes != (set(arbiter.votes) if arbiter else set()):
        raise ValueError("Arbiter required for exactly: " + ", ".join(sorted(disputes)))
    if arbiter:
        if any(v.neighbor != "independent" for v in arbiter.votes.values()):
            raise ValueError("Unresolved similarity review")
        for key, vote in arbiter.votes.items():
            for field in ("old", "new"):
                agreed = getattr(a.votes[key], field)
                if agreed == getattr(b.votes[key], field) and getattr(vote, field) != agreed:
                    raise ValueError("Cannot change an agreed policy outcome")
        labels.update(arbiter.votes)
    return labels, len(disputes)


def score(case, docs, label, source):
    arms = []
    for doc, decision in zip(docs, (label.old, label.new), strict=True):
        clause = next(c for c in doc.clauses if c.key == label.clause)
        trace = sandbox.simulate(case, doc, "none")
        arms.append(replay.reference(trace, clause, decision))
    return score_evidence(case.id, label, source, *arms, revision="holdout-v1")


def score_evidence(
    case_id: Key,
    label: Vote,
    source: Hash,
    before: replay.Evidence,
    after: replay.Evidence,
    *,
    revision: Literal["holdout-v1", "transition-preview-v1"],
):
    """Rescore two independent observations without registering a holdout."""
    result = replay.rescore(
        replay.Record(
            adapter="returns-sandbox-v3",
            request=sandbox.SimulationRequest(case_id=case_id),
            dataset_digest=source,
            oracle_revision=revision,
            oracle_digest=digest(label.model_dump()),
            before=before,
            after=after,
        )
    )
    finding = inspect(result)
    ok = not (
        finding.violations
        or finding.unknown
        or result.evaluation.before.failures
        or result.evaluation.before.unknown
        or result.evaluation.after.unknown
    )
    return {"trace": result.id, "passed": ok}


def check_packet(conn, packet: Packet, draft: Hash):
    source = digest(packet.model_dump(mode="json"))
    if get(conn, "holdout-draft", draft)["packet"] != source:
        raise ValueError("Packet changed after screening")
    return source


def agreement_report(packet: Packet, a: Sheet | PartialSheet, b: Sheet | PartialSheet):
    """Keep the two splits separate and never expose the IDs of disputed private cases."""
    validate_pair(packet, a, b)
    report = {}
    for split in ("calibration", "locked"):
        ids = [x.case.id for x in packet.inputs if x.split == split]
        versions = by_version(ids, a.votes, b.votes)
        summary = versions.model_dump(mode="json")
        for row in summary.values():
            row["dispute_count"] = len(row.pop("disputes"))
        report[split] = summary
    return report


def freeze(
    conn,
    packet: Packet,
    a: Sheet,
    b: Sheet,
    arbiter: Sheet | None = None,
    *,
    clarifications=(),
    decisions: followup.Decisions | None = None,
):
    source = check_packet(conn, packet, a.draft)
    if packet.plan is not None:
        raise ValueError("Paired experiments cannot be frozen as baseline release evidence")
    agreement = agreement_report(packet, a, b)
    if decisions is not None:
        if arbiter is not None:
            raise ValueError("Choose a single adjudication method")
        arbiter = Sheet(
            draft=a.draft,
            seat="arbiter",
            reviewer=decisions.reviewer,
            votes=followup.resolve(a, b, decisions),
        )
    labels, disputes = reconcile(packet, a, b, arbiter, clarifications=clarifications)
    ws = store.workspace(conn)
    docs = (ws.comparison.before, ws.comparison.after)
    if packet.policies != [d.model_dump(mode="json") for d in docs]:
        raise ValueError("Re-review the changed policy")
    if (
        len(packet.inputs) != 40
        or len({x.case.family for x in packet.inputs}) != 40
        or sum(x.split == "locked" for x in packet.inputs) != 25
    ):
        raise ValueError("Incomplete purchase-date cohort")
    reservation = splits.reserve(
        conn, splits.Reservation(cases=batch(packet.inputs).cases, check_id=packet.check_id)
    )
    commit, code = build_identity()
    snapshot = {
        "draft": a.draft,
        "reservation": reservation["id"],
        "policy": [d.digest for d in docs],
        "ballots": [digest(x.model_dump(mode="json")) for x in (a, b, arbiter) if x],
        "labels": digest({k: v.model_dump() for k, v in labels.items()}),
        "disputes": disputes,
        "agreement": agreement,
        "source": source,
        "review": followup.status(a, b),
        "clarifications": [followup.fingerprint(note) for note in clarifications],
        "decisions": followup.fingerprint(decisions) if decisions else None,
        "resolved_review": followup.status(a, b, clarifications),
        "commit": commit,
        "code": code,
    }
    for split in ("calibration", "locked"):
        results = [
            score(x.case, docs, labels[x.case.id], source)
            for x in packet.inputs
            if x.split == split
        ]
        snapshot[split] = {
            "total": len(results),
            "passed": sum(r["passed"] for r in results),
            "digest": digest(results),
        }
        if not all(r["passed"] for r in results):
            break
    key = put(conn, "holdout", snapshot)
    append(conn, "holdout/" + a.draft, 0, key, "freeze")
    return {
        "id": key,
        "disputes": disputes,
        "agreement": agreement,
        "calibration": snapshot["calibration"],
        "locked": snapshot.get("locked"),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--adjudicated", action="store_true")
    mode.add_argument("--decisions", action="store_true", help="Read the scoped decisions.json")
    mode.add_argument(
        "--review-status", action="store_true", help="Check blockers without scoring or freezing"
    )
    parser.add_argument(
        "--clarified", action="store_true", help="Read original reviewers' clarification files"
    )
    mode.add_argument(
        "--agreement-only",
        action="store_true",
        help="Check paired votes without freezing or executing any cases",
    )
    args = parser.parse_args()

    def read(name, model):
        return model.model_validate_json(
            (args.directory / (name + ".json")).read_text(encoding="utf8")
        )

    try:
        with db.make_engine().begin() as conn:
            packet = read("packet", Packet)
            if args.agreement_only:
                a, b = read("a", PartialSheet), read("b", PartialSheet)
                check_packet(conn, packet, a.draft)
                print(json.dumps({"agreement": agreement_report(packet, a, b)}, indent=2))
                return 0
            a, b = read("a", Sheet), read("b", Sheet)
            check_packet(conn, packet, a.draft)
            validate_pair(packet, a, b)
            notes = []
            if args.clarified:
                notes = [
                    read("clarify-" + s.seat, followup.Clarification)
                    for s in (a, b)
                    if followup.flagged(s)
                ]
                if not notes:
                    raise ValueError("No clarification required")
            if args.review_status:
                print(
                    json.dumps(
                        {
                            "original": followup.status(a, b),
                            "current": followup.status(a, b, notes),
                        },
                        indent=2,
                    )
                )
                return 0
            result = freeze(
                conn,
                packet,
                a,
                b,
                read("arbiter", Sheet) if args.adjudicated else None,
                clarifications=notes,
                decisions=read("decisions", followup.Decisions) if args.decisions else None,
            )
    except OSError:
        print("Required review file missing or unreadable")
        return 2
    except ValidationError as exc:
        print("Incomplete or invalid review fields:", len(exc.errors()))
        return 2
    except (ValueError, HTTPException) as exc:
        print(str(exc))
        return 2
    print(json.dumps(result, indent=2))
    return int(not result["locked"] or result["locked"]["passed"] != 25)


if __name__ == "__main__":
    raise SystemExit(main())
