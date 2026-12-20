"""Verify the evidence producer independently of the lab 31 evaluator."""

import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from threading import Barrier

import pytest
from pydantic import ValidationError

from rule_replay.compare import consent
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
        assert set(run) == {"mode", "title", "events", "proof"}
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
