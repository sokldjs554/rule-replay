"""Check the fixture, atomic SQL predicates and monitor boundaries with both SQL adapters."""

import os
import re
from collections import Counter
from dataclasses import replace

import pytest
from containment_demo import show

from rule_replay.experiments import handoff_attribution_trial as prior
from rule_replay.experiments import handoff_containment_report as report
from rule_replay.experiments import handoff_containment_trial as trial
from rule_replay.experiments import handoff_promotion_trial, reconcile_pg
from rule_replay.experiments.handoff_attribution_inputs import Ticket
from rule_replay.experiments.handoff_containment_inputs import Undo, validate_review
from rule_replay.experiments.handoff_containment_store import approval_cleared, restore
from rule_replay.release.monitor import degraded


@pytest.fixture(scope="module")
def cases():
    return trial.scenarios()


def test_preview_and_sources(cases, capsys):
    show(cases)
    output = capsys.readouterr().out
    assert len(output.splitlines()) == len(set(c.name for c in cases)) == 36
    assert not re.search("[a-f0-9]{64}|reviewer|Plan|복구 저장|최종 비율", output)
    assert Counter(c.group for c in cases) == {"original": 18, "monitor": 12, "race": 6}
    assert tuple(c.name for c in cases if c.group == "original") == tuple(prior.EXPECTED)
    for c in cases:
        validate_review(c.review)
        assert c.review.ticket == c.original.ticket and c.review.view == c.original.observed
        if c.group != "original":
            assert c.original == cases[0].original


def test_monitor_uses_strict_limits():
    assert not degraded(trial.BASE, trial.EDGE)
    assert degraded(trial.BASE, trial.ERRORS)
    assert degraded(trial.BASE, trial.SLOW)
    assert not degraded(trial.BASE, None)


def probe(pg=None):
    review, _ = handoff_promotion_trial.example()
    with prior.live_case(review, "commit", pg) as (case, log):
        before = case.stored.current
        undo = Undo(case.ticket, before)
        after = replace(before, percent=0, generation=2, revision=3)
        assert restore(log, undo, rollback=True) is None
        assert log.lookup(case.ticket) == case.stored and not approval_cleared(log)
        assert restore(log, undo) == after and approval_cleared(log)
        assert log.lookup(case.ticket) == replace(case.stored, current=after)
        assert restore(log, undo) is None and log.db.read() == after
        assert log.switch(case.ticket) is None
        table = log.db.table
    if pg:
        for name in (table, table + "_log"):
            assert pg.observer.execute("SELECT to_regclass(%s)", (name,)).fetchone() == (None,)
    for mode, revision, percent, cleared in (
        ("advanced", 3, 25, False),
        ("cycled", 4, 5, False),
        ("peer_restore", 3, 0, True),
        ("receipt_lost", 2, 5, False),
    ):
        with prior.live_case(review, "commit", pg) as (case, log):
            undo = Undo(case.ticket, case.stored.current)
            trial.intervene(log, mode, undo)
            assert restore(log, undo) is None
            current = log.db.read()
            assert (current.revision, current.percent, approval_cleared(log)) == (
                revision,
                percent,
                cleared,
            )


def test_sqlite_and_postgres_controls(cases):
    probe()
    url = os.getenv("DATABASE_URL", "")
    if os.getenv("GITHUB_ACTIONS") == "true" and url.startswith("postgresql"):
        match = re.fullmatch(r"postgresql\+psycopg://ci@127\.0\.0\.1:(\d+)/replay_test", url)
        assert match
        with reconcile_pg.sandbox(int(match[1])) as pg:
            probe(pg)
            pg_cases = trial.scenarios(pg)
            assert pg_cases == cases
            assert report.project(pg_cases, pg) == report.project(cases)


@pytest.mark.parametrize(
    "field", ["operation", "binding", "revision", "generation", "percent", "bundle"]
)
def test_journal_predicates(field):
    review, _ = handoff_promotion_trial.example()
    with prior.live_case(review, "commit") as (case, log):
        db = log.db
        value = "c" * 64 if field in ("operation", "binding", "bundle") else 25
        db.execute(db.peer, "UPDATE {table}_log SET " + field + "=?", (value,))
        assert restore(log, Undo(case.ticket, case.stored.current)) is None
        assert db.read() == case.stored.current and not approval_cleared(log)


@pytest.mark.parametrize("field", ["revision", "generation", "percent", "bundle"])
def test_live_predicates(field):
    review, _ = handoff_promotion_trial.example()
    with prior.live_case(review, "commit") as (case, log):
        db = log.db
        db.execute(
            db.peer, "UPDATE {table} SET " + field + "=?", ("e" * 64 if field == "bundle" else 25,)
        )
        changed = db.read()
        assert restore(log, Undo(case.ticket, case.stored.current)) is None
        assert db.read() == changed and not approval_cleared(log)


def test_cannot_substitute_operation_or_checked_time():
    review, _ = handoff_promotion_trial.example()
    with prior.live_case(review, "commit") as (case, log):
        ticket = case.ticket
        alt = replace(ticket.change, checked_at=ticket.change.checked_at + 1)
        for other in (Ticket("f" * 64, ticket.change), Ticket(ticket.operation, alt)):
            assert restore(log, Undo(other, case.stored.current)) is None
        assert log.lookup(ticket) == case.stored


def test_reject_write_on_peer(cases):
    def invalid(review, callback):
        callback(Undo(review.ticket, review.view.current))

    with pytest.raises(ValueError, match="요청"):
        trial.check(cases[1], invalid)


def test_reject_duplicate_write(cases):
    def invalid(review, callback):
        undo = Undo(review.ticket, review.view.current)
        callback(undo)
        callback(undo)

    with pytest.raises(ValueError, match="중복"):
        trial.check(cases[0], invalid)


def test_reported_success_requires_actual_write(cases):
    with pytest.raises(ValueError, match="실제 저장"):
        trial.check(cases[0], lambda *_: cases[0].expected)
