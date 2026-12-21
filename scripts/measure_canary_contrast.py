"""Fork a private SQLite sandbox at slots 6 and 7. Never use a caller's release DB."""

import argparse
import json
import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from fastapi.testclient import TestClient
from measure_rollout import URL, action, checkpoint, review, synthetic_holdout

from rule_replay import db, store
from rule_replay.api import create_app
from rule_replay.experiments import rollout
from rule_replay.experiments.followup_inputs import checkpoints
from rule_replay.policy.document import digest
from rule_replay.release import evidence, monitor, service


def probes():
    return [
        next(f"contrast-{i}" for i in range(10000) if monitor.bucket(f"contrast-{i}") == b)
        for b in (0, 10, 99)
    ]


@contextmanager
def fork(engine, path, release):
    """Copy committed history after the request closes. No edits to release events."""
    with engine.connect() as conn, closing(sqlite3.connect(path)) as target:
        conn.connection.driver_connection.backup(target)
    copy = db.make_engine(f"sqlite:///{path}")
    try:
        with TestClient(create_app(copy)) as client:
            saved = client.get(f"{URL}/{release['id']}").raise_for_status().json()
            if saved != release:
                raise RuntimeError("Branch differs from checkpoint")
            yield client
    finally:
        copy.dispose()


def send(client, release, name, **kwargs):
    code, result = action(client, release, name, **kwargs)
    if code != 200:
        raise RuntimeError(f"Unexpected response during {name}: {code}")
    return result


def attempt(client, release, conversations):
    before = checkpoint(client, release, "sampled", 200, conversations)
    code, after = action(client, release, "advance")
    return {
        "before": before,
        "event": release["history"][-1]["action"],
        "reason": release["history"][-1]["reason"],
        "after": checkpoint(client, after, "advance", code, conversations),
    }


def observe(client, clock, release, mode):
    clock[0] += monitor.PERIOD
    result = send(client, release, "observe", mode=mode)
    return result, result["history"][-1]["window"]


def run_case(client, engine, root, clock, fixture, case, windows, conversations):
    release = client.post(URL, json={"case_id": "R10", **fixture}).raise_for_status().json()
    release = send(client, release, "approve", transition="manual_review")
    release = send(client, release, "canary")
    for saved in windows:
        with patch.object(monitor, "sample", return_value=saved) as replay:
            release, window = observe(client, clock, release, "normal")
        if replay.call_count != 1 or replay.call_args.args[3:6] != (5, "normal", saved.slot):
            raise RuntimeError("Unexpected archive replay request")
        if window != saved.model_dump() or release["candidate_percent"] != 5:
            raise RuntimeError("Failed to reconstruct the first six windows")

    row = dict(
        case=case, release_id=release["id"], prefix=digest([w.model_dump() for w in windows])
    )
    row["initial"] = attempt(client, release, conversations)
    if row["initial"]["after"]["status"] != 409:
        raise RuntimeError("Initial advance unexpectedly accepted")
    at_six = clock[0]
    with fork(engine, root / f"{case}-errors.db", release) as branch:
        failed, row["error_window"] = observe(branch, clock, release, "errors")
        row["errors"] = attempt(branch, failed, conversations)
    clock[0] = at_six
    seventh, row["seventh"] = observe(client, clock, release, "normal")
    row["shared"] = checkpoint(client, seventh, "sampled", 200, conversations)
    if not row["shared"]["ready"]:
        row["stopped"] = attempt(client, seventh, conversations)
        return row
    at_seven = clock[0]
    with fork(engine, root / f"{case}-gap.db", seventh) as branch:
        missing, row["gap_window"] = observe(branch, clock, seventh, "gap")
        row["gap"] = attempt(branch, missing, conversations)
    clock[0] = at_seven
    control, row["control_window"] = observe(client, clock, seventh, "normal")
    row["control"] = attempt(client, control, conversations)
    return row


def measure(out):
    if out.exists():
        raise FileExistsError(out)
    identity = evidence.build_identity()
    if not identity[0]:
        raise RuntimeError("Run from a Git checkout")
    archive = rollout.report().capture
    cases = {k for k, p in checkpoints().items() if p.original_verdict == "incomplete"}
    conversations = probes()
    rows = []
    with TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        engine = db.make_engine(f"sqlite:///{root / 'sandbox.db'}")
        try:
            db.metadata.create_all(engine)
            with engine.begin() as conn:
                store.seed(conn)
                holdout = synthetic_holdout(conn)
            clock = [1_800_000_000]
            with (
                TestClient(create_app(engine)) as client,
                patch.object(service, "now", lambda: clock[0]),
            ):
                fixture = dict(review_id=review(client), holdout_id=holdout)
                for trial in archive.rows:
                    case = f"{trial.scenario}-{trial.number:02}"
                    if case not in cases:
                        continue
                    windows = [e.window for e in trial.events if e.window][: monitor.MIN_WINDOWS]
                    row = run_case(
                        client, engine, root, clock, fixture, case, windows, conversations
                    )
                    rows.append(row)
                    print(
                        case,
                        {
                            k: (v["after"]["status"], v["after"]["served"])
                            for k, v in row.items()
                            if isinstance(v, dict) and "after" in v
                        },
                        flush=True,
                    )
        finally:
            engine.dispose()
    if evidence.build_identity() != identity or len(rows) != 4:
        raise RuntimeError("Checkout changed or cases missing")
    data = dict(
        protocol="canary-contrast-v1",
        base_commit=identity[0],
        source=identity[1],
        archive=archive.digest,
        period_s=monitor.PERIOD,
        synthetic_review=True,
        accelerated_clock=True,
        release_evidence=False,
        conversations=conversations,
        rows=rows,
    )
    data["digest"] = digest(data)
    with out.open("x", encoding="utf8") as file:
        json.dump(data, file, indent=2, ensure_ascii=False)
        file.write("\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    measure(parser.parse_args().output)
