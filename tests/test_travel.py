"""Travel supplier audits and contract checks. No student verdict is embedded here."""

from concurrent.futures import ThreadPoolExecutor

import pytest

from rule_replay.compare import travel
from rule_replay.compare.state import StateDiff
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
