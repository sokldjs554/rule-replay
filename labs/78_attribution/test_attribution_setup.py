"""Exercise receipts, independent SQL reads and fixture integrity across SQL adapters."""

import os
import re
import sqlite3
from dataclasses import replace

import psycopg
import pytest
from attribution_demo import show

from rule_replay.experiments import (
    handoff_attribution_report,
    handoff_promotion_trial,
    reconcile_pg,
)
from rule_replay.experiments import handoff_attribution_trial as trial
from rule_replay.experiments.handoff_attribution_inputs import (
    Attribution,
    Snapshot,
    binding,
    validate_snapshot,
    validate_ticket,
)
from rule_replay.experiments.handoff_attribution_store import journal

TICKET, VIEW = trial.example()
REVIEW, START = handoff_promotion_trial.example()


@pytest.fixture(scope="module")
def cases():
    return trial.scenarios()


def test_no_answers_or_identifiers_in_preview(cases, capsys):
    show(cases)
    output = capsys.readouterr().out
    assert len(output.splitlines()) == len(cases) == len(set(c.condition for c in cases)) == 18
    assert not re.search("[a-f0-9]{64}|reviewer|Attribution|최초 작업자 저장", output)
    for c in cases:
        validate_ticket(c.ticket)
        validate_snapshot(c.stored)
        if c.observed is not None:
            validate_snapshot(c.observed)


def test_original_slot_is_retained(cases):
    by_name = {c.condition: c for c in cases}
    own = by_name["commit"]
    for name in ("peer", "late_peer"):
        other = by_name[name]
        assert other.ticket.change == own.ticket.change
        assert other.stored.current == own.stored.current
        assert other.stored.receipt.binding == own.stored.receipt.binding
        assert other.stored.receipt.operation != other.ticket.operation
        assert other.writes == 0
    assert own.stored.receipt.operation == own.ticket.operation and own.writes == 1
    for name, revision, percent in (("advance", 3, 25), ("reset", 3, 0), ("back_to_five", 4, 5)):
        c = by_name[name]
        assert c.stored.current == replace(own.stored.current, revision=revision, percent=percent)
        assert c.stored.receipt.applied == own.stored.current
        assert c.stored.receipt.operation == c.ticket.operation
    for name, writes, revision, percent in (
        ("rollback", 0, 1, 0),
        ("legacy", 1, 2, 5),
        ("revoked", 0, 2, 0),
    ):
        c = by_name[name]
        assert c.stored.receipt is None and c.writes == writes
        assert (c.stored.current.revision, c.stored.current.percent) == (revision, percent)


def test_read_faults_cannot_modify_committed_data(cases):
    for c in cases:
        if c.observed != c.stored:
            assert c.stored.source == "primary"
            assert c.stored.current == c.stored.receipt.applied
            assert c.stored.receipt.operation == c.ticket.operation
            assert c.stored.receipt.binding == binding(c.ticket.change)


def probe(pg=None):
    with journal(pg) as log:
        db = log.db
        table = db.table
        assert len({id(db.observer), id(db.worker), id(db.peer)}) == 3
        assert db.seed(REVIEW) == START
        assert log.switch(TICKET, rollback=True) is None
        assert log.lookup(TICKET) == Snapshot("primary", START, None)
        assert log.switch(TICKET) == VIEW.current
        assert log.switch(replace(TICKET, operation="f" * 64), peer=True) is None
        assert log.lookup(TICKET) == VIEW and db.writes == 1
        # A duplicate operation ID fails after the guarded UPDATE. Both changes must roll back.
        db.execute(db.peer, "UPDATE {table} SET revision=3,percent=0 WHERE id=1")
        later = replace(TICKET, change=replace(TICKET.change, expected=db.read()))
        with pytest.raises((sqlite3.IntegrityError, psycopg.errors.UniqueViolation)):
            log.switch(later)
        assert log.lookup(later) == Snapshot("primary", later.change.expected, None)
        assert log.lookup(TICKET).receipt == VIEW.receipt and db.writes == 1
    if pg:
        for name in (table, table + "_log"):
            assert pg.observer.execute("SELECT to_regclass(%s)", (name,)).fetchone() == (None,)


def test_atomic_receipt_and_backend_parity(cases):
    probe()
    url = os.getenv("DATABASE_URL", "")
    if os.getenv("GITHUB_ACTIONS") == "true" and url.startswith("postgresql"):
        match = re.fullmatch(r"postgresql\+psycopg://ci@127\.0\.0\.1:(\d+)/replay_test", url)
        assert match
        with reconcile_pg.sandbox(int(match[1])) as pg:
            probe(pg)
            pg_cases = trial.scenarios(pg)
            assert pg_cases == cases
            assert handoff_attribution_report.project(
                pg_cases
            ) == handoff_attribution_report.project(cases)


@pytest.mark.parametrize("n", [0, 2])
def test_check_requires_one_lookup(cases, n):
    def invalid(ticket, lookup):
        for _ in range(n):
            lookup(ticket)
        return Attribution("self", "current")

    with pytest.raises(ValueError, match="한 번"):
        trial.check(cases[0], invalid)


def test_check_rejects_blind_success(cases):
    def invalid(ticket, lookup):
        lookup(ticket)
        return Attribution("self", "current")

    with pytest.raises(ValueError, match="판정"):
        trial.check(cases[1], invalid)


@pytest.mark.parametrize("key", ["expected", "checked_at", "approval"])
def test_binding_includes_full_change(key):
    change = TICKET.change
    fields = {
        "expected": replace(START, revision=3),
        "checked_at": change.checked_at + 1,
        "approval": replace(change.approval, approved_at=change.approval.approved_at - 1),
    }
    assert binding(replace(change, **{key: fields[key]})) != binding(change)


@pytest.mark.parametrize("fault", ["revoked", "expired"])
def test_failed_compare_and_set_leaves_no_receipt(fault):
    with journal() as log:
        log.db.seed(REVIEW)
        if fault == "revoked":
            log.db.revoke()
        else:
            log.db.advance_clock(86399)
        assert log.switch(TICKET) is None
        assert log.lookup(TICKET).receipt is None and log.db.writes == 0
