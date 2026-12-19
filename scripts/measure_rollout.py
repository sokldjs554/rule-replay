"""Exercise the sandbox release API in a disposable store with an accelerated clock."""

import argparse
import json
from contextlib import nullcontext
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from fastapi.testclient import TestClient

from rule_replay import db, store
from rule_replay.api import create_app
from rule_replay.holdout import freeze, packet
from rule_replay.policy.document import digest
from rule_replay.release import evidence, monitor, service

SCENARIOS = ("normal", "failure", "sha", "gap", "incident")
FAILURES = ("missing", "reject", "refund", "duplicate", "stale_limit")
URL = "/v1/releases"


def synthetic_holdout(conn):
    """Only the sandbox protocol is under test. No real ballots are loaded or exported."""

    def fixture_neighbors(rows, known):
        return [packet.Match(case_id=x.case.id, other="R10", cosine=0.8) for x in rows]

    items = packet.generate(142)
    draft = packet.build(conn, items, fixture_neighbors)
    key = packet.register(conn, draft)
    votes = {}
    for item in items:
        case = item.case
        age = (case.requested.date() - case.purchase.date()).days
        votes[case.id] = dict(
            old="승인" if age <= 7 else "거절",
            new="검토" if case.purchase.month == 11 else "거절" if age > 14 else "승인",
            clause="standard",
            basis="배포 실험 전용 합성 판정",
            neighbor="independent",
        )
    sheets = [
        freeze.Sheet(draft=key, seat=s, reviewer="fixture-" + s, votes=votes) for s in ("a", "b")
    ]
    frozen = freeze.freeze(conn, draft, *sheets)
    if not frozen["locked"] or frozen["locked"]["passed"] != 25:
        raise RuntimeError("Synthetic control failed")
    return frozen["id"]


def review(client):
    sheet = client.post("/v1/reviews").raise_for_status().json()
    for seat in ("a", "b"):
        client.post(
            f"/v1/reviews/{sheet['id']}/seats/{seat}/T01",
            json={
                "target": sheet["target"],
                "clause": "standard",
                "old": "거절",
                "new": "검토",
                "note": "시행 전 구매의 경과 규정이 없어 수동 검토합니다.",
            },
        ).raise_for_status()
    return sheet["id"]


def action(client, release, name, **extra):
    path = f"{URL}/{release['id']}"
    body = dict(revision=release["revision"], bundle=release["history"][0]["bundle"], **extra)
    response = client.post(f"{path}/{name}", json=body)
    if response.status_code == 409:
        return 409, client.get(path).raise_for_status().json()
    return response.status_code, response.raise_for_status().json()


def checkpoint(client, release, step, status, conversations):
    path = f"{URL}/{release['id']}"
    current = client.get(path).raise_for_status().json()
    if current != release:
        raise RuntimeError("Read-back mismatch")
    served = []
    for conversation in conversations:
        probe = client.post(path + "/probe", json=dict(conversation=conversation, case_id="R10"))
        served.append(probe.raise_for_status().json()["version"])
    return dict(
        step=step,
        status=status,
        revision=current["revision"],
        percent=current["candidate_percent"],
        served=served,
        generation=current["generation"],
        decision=current["decision"]["status"],
        reasons=current["decision"]["reasons"],
        stale=current["stale"],
        ready=bool(current["progress"] and current["progress"]["ready"]),
    )


def trial(client, clock, fixture, scenario, number, identity):
    conversations = [
        next(
            f"trial-{number}-{i}"
            for i in range(10000)
            if monitor.bucket(f"trial-{number}-{i}") == bucket
        )
        for bucket in (0, 99)
    ]
    fault = FAILURES[(number - 1) % len(FAILURES)] if scenario == "failure" else "none"
    response = client.post(URL, json={"case_id": "R10", "fault": fault, **fixture})
    release = response.raise_for_status().json()
    if not release["evidence"]["holdout_passed"] or not release["evidence"]["review_confirmed"]:
        raise RuntimeError("Incomplete synthetic evidence")
    steps = []

    def record(name, status):
        steps.append(checkpoint(client, release, name, status, conversations))

    def send(name, **extra):
        nonlocal release
        code, release = action(client, release, name, **extra)
        if name != "observe" or extra["mode"] != "normal" or code != 200:
            record(name, code)
        return code

    def observe(mode):
        clock[0] += monitor.PERIOD
        return send("observe", mode=mode)

    record("verify", response.status_code)
    send("approve", transition="manual_review")
    commit, source = identity
    changed = digest(["synthetic-sha", commit, number])[:40]
    change = patch.object(evidence, "build_identity", return_value=(changed, source))
    with change if scenario == "sha" else nullcontext():
        code = send("canary")
        if code == 200 and scenario in ("normal", "gap"):
            for _ in range(2 if scenario == "normal" else 1):
                for _ in range(monitor.MIN_WINDOWS):
                    if observe("normal") != 200 or not release["candidate_percent"]:
                        break
                record("sampled", 200)
                if scenario == "gap":
                    observe("gap")
                if send("advance") != 200:
                    break
        elif code == 200 and scenario == "incident":
            if number % 2:
                send("observe", mode="critical")
            else:
                observe("errors")
                observe("errors")
            send("advance")
        last = release["evidence"]
        return dict(
            scenario=scenario,
            number=number,
            release_id=release["id"],
            fault=fault,
            conversations=conversations,
            commit=last["commit"],
            original_bundle=release["history"][0]["bundle"],
            final_bundle=last["bundle"],
            steps=steps,
            events=[
                dict(
                    action=e["action"],
                    percent=e["percent"],
                    reason=e["reason"],
                    window=e["window"],
                    elapsed_s=e["at"] - release["history"][0]["at"],
                )
                for e in release["history"]
            ],
        )


def measure(out, smoke):
    out.mkdir(parents=True, exist_ok=False)
    identity = evidence.build_identity()
    if not identity[0]:
        raise RuntimeError("Run from a Git checkout")
    rows = []
    with TemporaryDirectory(dir=out) as tmp:
        engine = db.make_engine(f"sqlite:///{Path(tmp).resolve()}/sandbox.db")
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
                for n in range(1, (2 if smoke else 20) + 1):
                    for scenario in SCENARIOS:
                        row = trial(client, clock, fixture, scenario, n, identity)
                        rows.append(row)
                        print(
                            n,
                            scenario,
                            [
                                (s["step"], s["status"], s["percent"], s["served"])
                                for s in row["steps"]
                            ],
                            flush=True,
                        )
        finally:
            engine.dispose()
    if evidence.build_identity() != identity:
        raise RuntimeError("Checkout changed while measuring")
    raw = dict(
        protocol="sandbox-rollout-v1",
        base_commit=identity[0],
        source=identity[1],
        period_s=monitor.PERIOD,
        synthetic_review=True,
        accelerated_clock=True,
        rows=rows,
    )
    raw["digest"] = digest(raw)
    (out / "rollout.json").write_text(
        json.dumps(raw, ensure_ascii=False, indent=2) + "\n", encoding="utf8"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--smoke", action="store_true", help="Two rounds per scenario")
    args = parser.parse_args()
    measure(args.output, args.smoke)
