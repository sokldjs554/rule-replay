"""Check travel evidence and decisions independently from the simulated supplier."""

from concurrent.futures import ThreadPoolExecutor
from itertools import product

import pytest
from pydantic import ValidationError

from rule_replay.compare import travel
from rule_replay.compare.state import StateDiff
from rule_replay.compare.travel_review import Receipts, classify_trip, fold_notices
from rule_replay.policy.document import digest


@pytest.fixture(scope="module")
def runs():
    return {r.mode: r for r in travel.report().runs}


def test_travel_api_reproducible_and_separate(client):
    url = "/v1/experiments/travel"
    body = client.get(url).json()
    assert client.get(url).json() == body
    assert body["scope"] == "synthetic-travel" and body["release_evidence"] is False
    assert body["digest"] == digest([body["goal"], body["runs"]])
    assert len({r["observed"]["run_id"] for r in body["runs"]}) == 7
    assert body["goal"]["fields"] == {"tickets": "1", "hotel": "cancelled"}
    assert body["goal"]["effects"] == ["issue", "book", "cancel"]
    assert client.post(url, json={"mode": "late"}).status_code == 405


def test_each_run_uses_a_private_ledger():
    with ThreadPoolExecutor(max_workers=3) as pool:
        reports = list(pool.map(lambda _: travel.report(), range(3)))
    assert reports[0] == reports[1] == reports[2]


def test_revision_change_precedes_out_of_order_callbacks(runs):
    r = runs["late"]
    assert r.diff == StateDiff()
    assert [s.kind for s in r.steps] == [
        "intent",
        "command",
        "timeout",
        "lookup",
        "command",
        "intent",
        "command",
        "callback",
        "callback",
        "callback",
        "audit",
    ]
    assert [(n.resource, n.revision, n.state) for n in r.notices()] == [
        ("hotel", 2, "cancelled"),
        ("flight", 1, "issued"),
        ("hotel", 1, "booked"),
    ]
    assert r.observed.fields["hotel"] == "cancelled"


@pytest.mark.parametrize(("mode", "same", "tickets"), [("retry", True, 1), ("reissue", False, 2)])
def test_retry_keys_and_supplier_writes(runs, mode, same, tickets):
    run = runs[mode]
    requests = [s.key for s in run.steps if s.kind == "command" and "/flight/" in s.key]
    assert len(requests) == 2 and (requests[0] == requests[1]) is same
    assert run.steps[3].kind == "lookup" and run.steps[4].kind == "command"
    notices = [n for n in run.notices() if n.resource == "flight"]
    assert len(notices) == 2 and (notices[0] == notices[1]) is same
    assert run.observed.effects.count("issue") == tickets
    assert run.diff.extra_effects == (() if same else ("issue",))


def test_same_callbacks_can_hide_different_ledgers(runs):
    pending, silent = runs["pending"], runs["silent"]
    assert pending.notices() == silent.notices()
    assert pending.diff.missing_effects == ("cancel",) and pending.diff.changed_fields == (
        "hotel",
    )
    assert silent.diff == StateDiff()
    assert runs["late"].notices() == runs["reopen"].notices()
    assert runs["reopen"].diff.extra_effects == ("book",)
    assert runs["reopen"].observed.fields["hotel"] == "booked"


def test_no_ledger_is_distinct_from_zero_writes(runs):
    lost = runs["unavailable"]
    assert lost.observed.effects is None and lost.observed.fields == {}
    assert lost.diff.effects_unknown and not lost.diff.missing_effects
    assert lost.notices() == runs["late"].notices()
    assert sum(s.kind == "command" and "/flight/" in s.key for s in lost.steps) == 1


def test_travel_api_returns_review_per_run(client):
    body = client.get("/v1/experiments/travel").json()
    runs = {row["mode"]: row for row in body["runs"]}
    assert {key: row["status"] for key, row in runs.items()} == {
        "late": "resolved",
        "retry": "resolved",
        "reissue": "violation",
        "pending": "pending",
        "silent": "pending",
        "unavailable": "unknown",
        "reopen": "violation",
    }
    for mode, row in runs.items():
        assert row["receipts"] == {
            "flight_confirmed": True,
            "hotel_confirmed": mode not in {"pending", "silent"},
            "duplicates": int(mode == "retry"),
            "stale": 1,
        }
    assert (
        runs["late"]["receipts"] == runs["unavailable"]["receipts"] == runs["reopen"]["receipts"]
    )
    runs["silent"]["status"] = "resolved"
    assert digest([body["goal"], body["runs"]]) != body["digest"]


@pytest.mark.parametrize("revision", [True, 1.0, "1"])
def test_revision_is_an_integer_before_folding(revision):
    with pytest.raises(ValidationError):
        travel.Notice(event_id="id", resource="flight", revision=revision, state="issued")


def test_notice_sequences_against_distinct_ids():
    ticket = travel.Notice(event_id="F", resource="flight", revision=1, state="issued")
    old = travel.Notice(event_id="B", resource="hotel", revision=1, state="booked")
    cancel = travel.Notice(event_id="C", resource="hotel", revision=2, state="cancelled")
    pool = (
        ticket,
        ticket.model_copy(update={"event_id": "f"}),
        old,
        old.model_copy(update={"event_id": "b"}),
        cancel,
    )
    for size in range(6):
        for rows in product(pool, repeat=size):
            ids = {n.event_id for n in rows}
            assert fold_notices(rows) == Receipts(
                bool(ids & {"F", "f"}), "C" in ids, size - len(ids), len(ids & {"B", "b"})
            ), rows


def test_trip_verdict_against_highest_severity():
    # Each independent signal contributes a severity, including absent confirmations.
    statuses = ("resolved", "pending", "unknown", "violation")
    signals = {
        "missing_fields": (("hotel",), 2),
        "unexpected_fields": (("fare",), 3),
        "changed_fields": (("hotel",), 1),
        "forbidden_fields": (("payment",), 3),
        "reads_differ": (True, 2),
        "missing_effects": (("cancel",), 1),
        "extra_effects": (("issue",), 3),
        "effects_unknown": (True, 2),
    }
    for bits in product((False, True), repeat=len(signals)):
        enabled = [key for key, on in zip(signals, bits, strict=True) if on]
        diff = StateDiff(**{key: signals[key][0] for key in enabled})
        severity = max((signals[key][1] for key in enabled), default=0)
        for flight, hotel in product((False, True), repeat=2):
            receipts = Receipts(flight, hotel, duplicates=2, stale=1)
            expected = statuses[max(severity, int(not flight), int(not hotel))]
            assert classify_trip(diff, receipts) == expected, (diff, receipts)
