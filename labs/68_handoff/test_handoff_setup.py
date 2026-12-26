"""Verify the predecessor, insert-only queue and submitted replay against isolated fixtures."""

import os
import re
from collections import Counter
from dataclasses import fields, replace

import pytest

from rule_replay.experiments import handoff_trial as trial
from rule_replay.experiments import reconcile_pg, triage_report
from rule_replay.experiments.handoff import audit_resolution, submit_handoff
from rule_replay.experiments.handoff_inputs import (
    Event,
    Notice,
    Resolution,
    Stored,
    Ticket,
    ticket_for,
    validate_notice,
    validate_stored,
)
from rule_replay.experiments.handoff_queue import temporary_queue
from rule_replay.experiments.reconcile_trial import Script

EVENT = trial.example()
TICKET = ticket_for(EVENT)
OTHER = "f" * 64


@pytest.mark.parametrize(("model", "n"), [("0.5B", 1), ("1.5B", 10)])
def test_separate_queue_and_resolution_counts(model, n):
    replay = trial.run(model, Script())
    assert replay.deliveries == () and replay.puts == 21 * n and replay.tickets == 7 * n
    assert all(r.result is None and not r.errors for r in replay.rows)
    base = [r for r in replay.rows if r.condition == "base"]
    reports = [r for r in replay.rows if r.condition == "reported"]
    extra = [r for r in replay.rows if r.condition not in ("base", "reported")]
    assert len(base) == len(reports) == 7 * n
    assert not any(r.reads or r.saved for r in base)
    assert Counter(r.scenario for r in base) == {name: n for name in trial.REPORTED}
    assert sum(r.reads for r in reports) == 6 * n
    assert not any(r.saved for r in reports)
    assert Counter(r.condition for r in extra) == {c.name: n for c in trial.EXTRA}
    assert len(extra) == 10 * n and sum(r.reads for r in extra) == 7 * n
    assert sum(r.saved for r in extra) == 8 * n
    assert all(r.scenario == "lost-rollback" for r in extra)
    url = os.getenv("DATABASE_URL", "")
    if os.getenv("GITHUB_ACTIONS") == "true" and url.startswith("postgresql"):
        match = re.fullmatch(r"postgresql\+psycopg://ci@127\.0\.0\.1:(\d+)/replay_test", url)
        assert match, "Only the dedicated loopback CI service is allowed"
        with reconcile_pg.sandbox(int(match[1])) as pg:
            assert pg.first.info.server_version // 10000 == 17
            assert trial.run(model, pg) == replay
            submitted = trial.run(model, pg, submit_handoff, audit_resolution)
            assert submitted == trial.run(model, Script(), submit_handoff, audit_resolution)
            assert all(not row.errors for row in submitted.rows)


def test_predecessor_integrity(monkeypatch):
    monkeypatch.setattr(triage_report, "FINGERPRINT", "stale")
    with pytest.raises(ValueError):
        trial.run("0.5B", Script())


def test_ticket_excludes_private_fields_and_grading_data():
    assert [f.name for f in fields(Ticket)] == ["incident", "reason", "retries", "evidence"]
    assert [f.name for f in fields(Event)] == ["incident", "intent", "reason", "retries"]
    assert EVENT.intent.binding not in repr(TICKET)
    assert EVENT.intent.key not in repr(TICKET)
    assert len(TICKET.evidence) == 64 and ticket_for(EVENT) == TICKET


@pytest.mark.parametrize(
    "patch",
    [
        {"incident": OTHER},
        {"reason": "changed"},
        {"retries": 0},
        {"intent": replace(EVENT.intent, key=OTHER)},
        {"intent": replace(EVENT.intent, binding=OTHER)},
        {"intent": replace(EVENT.intent, revision=8)},
        {"intent": replace(EVENT.intent, route=replace(EVENT.intent.route, reason="unchanged"))},
    ],
)
def test_seal_binds_every_field(patch):
    assert ticket_for(replace(EVENT, **patch)).evidence != TICKET.evidence


def test_same_order_can_have_two_independent_incidents():
    other = ticket_for(replace(EVENT, incident=OTHER))
    with temporary_queue() as q:
        assert q.put(TICKET) == Stored(True, TICKET)
        assert q.put(other) == Stored(True, other)
        assert set(q.tickets()) == {TICKET, other}
    with temporary_queue() as q:
        assert not q.tickets()


@pytest.mark.parametrize(
    "changed",
    [
        TICKET,
        replace(TICKET, evidence=OTHER),
        replace(TICKET, reason="missing"),
        replace(TICKET, retries=0),
    ],
)
def test_first_insert_wins(changed):
    with temporary_queue() as q:
        q.put(TICKET)
        assert q.put(changed) == Stored(False, TICKET)
        assert q.tickets() == (TICKET,) and q.puts == 2


@pytest.mark.parametrize(
    "patch",
    [
        {"incident": ""},
        {"incident": "a" * 63},
        {"incident": "Z" * 64},
        {"reason": "locked"},
        {"reason": "matched"},
        {"retries": False},
        {"retries": 2},
        {"retries": -1},
        {"intent": None},
        {"intent": replace(EVENT.intent, key="bad")},
    ],
)
def test_bad_event(patch):
    with pytest.raises(ValueError):
        ticket_for(replace(EVENT, **patch))


@pytest.mark.parametrize(
    "bad",
    [
        None,
        {},
        replace(TICKET, evidence="bad"),
        replace(TICKET, retries=True),
        replace(TICKET, reason="timeout"),
    ],
)
def test_bad_ticket(bad):
    with pytest.raises(ValueError):
        validate_stored(Stored(True, bad))
    with pytest.raises(ValueError):
        validate_notice(Notice(bad, "recorded"))


@pytest.mark.parametrize("bad", [None, "true", 1, 0])
def test_malformed_insert_flag(bad):
    with pytest.raises(ValueError):
        validate_stored(Stored(bad, TICKET))


def test_repeated_put_is_detected():
    def broken(event, put):
        put(ticket_for(event))
        put(ticket_for(event))

    with temporary_queue() as q, pytest.raises(ValueError, match="두 번"):
        trial._deliver(EVENT, q, broken)


def test_constant_result_cannot_pass():
    run = trial.run("0.5B", Script(), audit=lambda *_: Resolution("resolved", "matched"))
    assert any("reads" in r.errors for r in run.rows)
    assert all("result" in r.errors for r in run.rows if r.condition == "base")
