"""Freeze an offline review. Never accept client-supplied evaluation results."""

import argparse
import json
from pathlib import Path
from typing import Literal

from fastapi import HTTPException
from pydantic import Field, ValidationError

from rule_replay import db, store
from rule_replay.compare import replay, sandbox
from rule_replay.holdout.packet import Packet, batch
from rule_replay.models import Contract, Key, Outcome
from rule_replay.policy.document import digest
from rule_replay.registry import splits
from rule_replay.registry.storage import Hash, append, get, put
from rule_replay.release.evidence import build_identity, inspect


class Vote(Contract):
    old: Outcome
    new: Outcome
    clause: Literal["standard"]
    neighbor: Literal["independent", "related", "uncertain"]
    basis: str = Field(min_length=5, max_length=300, pattern=r"\S")


class Sheet(Contract):
    draft: Hash
    seat: Literal["a", "b", "arbiter"]
    reviewer: Key
    votes: dict[Key, Vote]


def reconcile(packet: Packet, a: Sheet, b: Sheet, arbiter: Sheet | None):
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
    labels = {}
    disputes = set()
    for key in ids:
        left, right = a.votes[key], b.votes[key]
        if left.neighbor != "independent" or right.neighbor != "independent":
            raise ValueError("Separate or replace potentially related families")
        if (left.old, left.new) != (right.old, right.new):
            disputes.add(key)
        else:
            labels[key] = left
    if disputes != (set(arbiter.votes) if arbiter else set()):
        raise ValueError("Arbiter required for exactly: " + ", ".join(sorted(disputes)))
    if arbiter:
        if any(v.neighbor != "independent" for v in arbiter.votes.values()):
            raise ValueError("Unresolved similarity review")
        labels.update(arbiter.votes)
    return labels, len(disputes)


def score(case, docs, label, source):
    arms = []
    for doc, decision in zip(docs, (label.old, label.new), strict=True):
        clause = next(c for c in doc.clauses if c.key == label.clause)
        trace = sandbox.simulate(case, doc, "none")
        arms.append(replay.reference(trace, clause, decision))
    result = replay.rescore(
        replay.Record(
            adapter="returns-sandbox-v3",
            request=sandbox.SimulationRequest(case_id=case.id),
            dataset_digest=source,
            oracle_revision="holdout-v1",
            oracle_digest=digest(label.model_dump()),
            before=arms[0],
            after=arms[1],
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


def freeze(conn, packet: Packet, a: Sheet, b: Sheet, arbiter: Sheet | None = None):
    source = digest(packet.model_dump(mode="json"))
    if get(conn, "holdout-draft", a.draft)["packet"] != source:
        raise ValueError("Packet changed after screening")
    labels, disputes = reconcile(packet, a, b, arbiter)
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
        "source": source,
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
        "calibration": snapshot["calibration"],
        "locked": snapshot.get("locked"),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--adjudicated", action="store_true")
    args = parser.parse_args()

    def read(name, model):
        return model.model_validate_json(
            (args.directory / (name + ".json")).read_text(encoding="utf8")
        )

    try:
        with db.make_engine().begin() as conn:
            result = freeze(
                conn,
                read("packet", Packet),
                read("a", Sheet),
                read("b", Sheet),
                read("arbiter", Sheet) if args.adjudicated else None,
            )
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
