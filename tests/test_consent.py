"""Verify the consent evidence, use history and erasure judgments."""

import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from itertools import product
from threading import Barrier

import pytest
from pydantic import ValidationError

from rule_replay.compare import consent
from rule_replay.compare.consent_review import Event, Proof, assess_erasure, invalid_uses
from rule_replay.policy.document import digest


@pytest.fixture(scope="module")
def runs():
    return {run.mode: run for run in consent.report().runs}


def test_scoped_read_only_report(client):
    url = "/v1/experiments/consent"
    result = client.get(url)
    assert result.status_code == 200
    body = result.json()
    assert body["scope"] == "synthetic-consent" and not body["release_evidence"]
    assert body["family"] == "MEM-01" and len(body["runs"]) == 9
    assert digest([body["family"], body["runs"]]) == body["digest"]
    assert client.get(url).json() == body
    assert client.post(url, json={}).status_code == 405
    assert "synthetic-only" not in result.text
    for run in body["runs"]:
        assert set(run) == {"mode", "title", "events", "proof", "violations", "erasure"}
        for e in run["events"]:
            assert set(e) == {"seq", "kind", "revision", "purpose"}


def test_distinct_histories_same_empty_storage(runs):
    expected = runs["guarded"].proof
    assert set(expected.model_dump().values()) == {"clear"}
    assert runs["late_read"].proof == runs["late_send"].proof == runs["old_job"].proof == expected
    assert runs["guarded"].events[5].kind == "blocked"
    assert runs["late_read"].events[5].kind == "read"
    assert runs["late_send"].events[5].kind == "dispatch"
    assert [(e.kind, e.revision) for e in runs["old_job"].events if e.purpose == "recommend"] == [
        ("grant", 1),
        ("schedule", 1),
        ("withdraw", 2),
        ("grant", 3),
        ("dispatch", 1),
    ]


def test_no_assumption_about_delivery_before_ack(runs):
    assert runs["pending"].events == runs["cancelled"].events
    assert [e.kind for e in runs["pending"].events][3:5] == ["dispatch", "withdraw"]
    assert runs["pending"].proof.provider == "unknown"
    assert runs["cancelled"].proof.provider == "clear"


@pytest.mark.parametrize(
    ("mode", "paths"),
    [("cache", {"cache", "search"}), ("restore", {"restore"}), ("replay", {"replay"})],
)
def test_residual_paths_are_observed_separately(runs, mode, paths):
    assert {k for k, v in runs[mode].proof.model_dump().items() if v == "present"} == paths
    assert runs[mode].proof.source == "clear"


def test_locked_withdrawal_races_leased_job(tmp_path):
    path = tmp_path / "consent.sqlite"
    barrier = Barrier(2)

    def attempt(action, *args):
        with closing(sqlite3.connect(path, isolation_level=None)) as worker:
            barrier.wait(timeout=10)
            action(worker, *args)

    with closing(sqlite3.connect(path, isolation_level=None)) as db:
        consent._init(db)
        consent._change(db, "recommend", True)
        consent._use(db, "schedule", "recommend", 1)
        with ThreadPoolExecutor(max_workers=2) as pool:
            a = pool.submit(attempt, consent._change, "recommend", False)
            b = pool.submit(attempt, consent._use, "dispatch", "recommend", 1)
            a.result()
            b.result()
        events = [r[0] for r in db.execute("SELECT kind FROM events ORDER BY seq")]
        assert events[2:] in (["withdraw", "blocked"], ["dispatch", "withdraw"])
        assert db.execute("SELECT COUNT(*) FROM provider").fetchone() == (
            events.count("dispatch"),
        )
        assert not db.execute("SELECT 1 FROM copies WHERE slot IN ('queue','cache')").fetchone()
        consent._change(db, "recommend", True)
        consent._use(db, "dispatch", "recommend", 1)
        assert db.execute("SELECT kind FROM events ORDER BY seq DESC LIMIT 1").fetchone() == (
            "blocked",
        )


@pytest.mark.parametrize(
    "fields",
    [
        {"kind": "grant"},
        {"kind": "delete", "revision": 1},
        {"kind": "read", "purpose": "support", "revision": True},
    ],
)
def test_invalid_scope(fields):
    with pytest.raises(ValidationError):
        consent.Event(seq=1, **fields)


def test_consent_api_keeps_decisions_independent(client):
    body = client.get("/v1/experiments/consent").json()
    runs = {r["mode"]: r for r in body["runs"]}
    assert {mode: (r["violations"], r["erasure"]) for mode, r in runs.items()} == {
        "guarded": ([], "verified"),
        "late_read": ([6], "verified"),
        "late_send": ([6], "verified"),
        "old_job": ([7], "verified"),
        "cache": ([6], "violation"),
        "replay": ([], "violation"),
        "restore": ([], "violation"),
        "pending": ([], "unknown"),
        "cancelled": ([], "verified"),
    }
    assert runs["guarded"]["proof"] == runs["late_read"]["proof"]
    assert runs["pending"]["events"] == runs["cancelled"]["events"]
    for field, value in (("violations", []), ("erasure", "unknown")):
        original = runs["late_read"][field]
        runs["late_read"][field] = value
        assert digest([body["family"], body["runs"]]) != body["digest"]
        runs["late_read"][field] = original


def test_erasure_against_all_observations():
    # Severity is independent of path and field order.
    paths = ("source", "index", "cache", "queue", "search", "replay", "restore", "provider")
    states = ("clear", "unknown", "present")
    outcomes = ("verified", "unknown", "violation")
    for levels in product(range(3), repeat=len(paths)):
        proof = Proof(**{path: states[level] for path, level in zip(paths, levels, strict=True)})
        assert assess_erasure(proof) == outcomes[max(levels)], proof


def test_authorization_across_interleaved_purposes():
    # Fixed histories and the only revision authorized at the end of each.
    histories = [
        ((), None),
        ((("grant", 1),), 1),
        ((("withdraw", 1),), None),
        ((("grant", 1), ("withdraw", 2)), None),
        ((("grant", 1), ("grant", 3)), 3),
        ((("grant", 1), ("withdraw", 2), ("grant", 4)), 4),
    ]
    purposes = ("recommend", "support")
    uses = ("schedule", "read", "reuse", "dispatch")
    for first, second in product(histories, repeat=2):
        pair = dict(zip(purposes, (first, second), strict=True))
        changes = sorted((rev, p, k) for p, (history, _) in pair.items() for k, rev in history)
        trace = tuple(
            Event(seq=i, kind=k, purpose=p, revision=r) for i, (r, p, k) in enumerate(changes, 1)
        )
        for deleted, purpose, kind, rev in product((False, True), purposes, uses, range(1, 5)):
            prefix = trace + ((Event(seq=10, kind="delete"),) if deleted else ())
            use = Event(seq=20, kind=kind, purpose=purpose, revision=rev)
            permitted = None if deleted else pair[purpose][1]
            expected = () if rev == permitted else (20,)
            assert invalid_uses((*prefix, use)) == expected, (prefix, use)
