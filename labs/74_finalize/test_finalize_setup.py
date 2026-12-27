"""These tests run on the starter without touching the two learner functions."""

import os
import re
from dataclasses import replace

import pytest
from finalize_demo import show

from rule_replay.experiments import handoff_finalize_trial as trial
from rule_replay.experiments import reconcile_pg
from rule_replay.experiments.handoff_finalize_inputs import Guard
from rule_replay.experiments.handoff_finalize_store import projection
from rule_replay.experiments.handoff_inputs import ticket_for
from rule_replay.experiments.handoff_trial import example

EVENT = example()
TICKET = ticket_for(EVENT)
INTENT = EVENT.intent
GUARD = Guard(TICKET, 3, INTENT.binding, INTENT.key, INTENT.revision + 1)


@pytest.fixture(scope="module")
def runs():
    return trial.replay()


def test_same_roster_and_databases(runs):
    assert [(r.model, r.orders, r.cases) for r in runs] == [("0.5B", 1, 7), ("1.5B", 10, 70)]
    url = os.getenv("DATABASE_URL", "")
    if os.getenv("GITHUB_ACTIONS") == "true" and url.startswith("postgresql"):
        match = re.fullmatch(r"postgresql\+psycopg://ci@127\.0\.0\.1:(\d+)/replay_test", url)
        assert match, "Only the dedicated loopback CI service is allowed"
        with reconcile_pg.sandbox(int(match[1])) as pg:
            assert pg.actor.info.server_version // 10000 == 17
            assert trial.replay(pg) == runs
            with projection(pg) as db:
                name = db.table
            assert pg.observer.execute("SELECT to_regclass(%s)", (name,)).fetchone() == (None,)


def test_preview_is_aggregate_only(runs, capsys):
    show(runs)
    out = capsys.readouterr().out
    assert len(out.splitlines()) == 18
    assert "작업자 저장 10" in out
    assert not re.search("[a-f0-9]{64}|Finding|Summary|합성 심사", out)
    for run in runs:
        assert len(run.groups) == 8
        assert run.groups[0].condition == "base" and run.groups[0].traces == ()
        assert all(g.summary is None and g.decision is None for g in run.groups)


@pytest.mark.parametrize(
    "name,worker,peer,lost,head,revision_delta,marker",
    [
        ("steady", 1, 0, False, 3, 0, 3),
        ("reopened", 0, 0, False, 4, 0, None),
        ("revised", 0, 0, False, 3, 1, None),
        ("peer", 0, 1, False, 3, 0, 3),
        ("lost_commit", 1, 0, True, 3, 0, 3),
        ("lost_rollback", 0, 0, True, 3, 0, None),
        ("lost_reopen", 1, 0, True, 4, 0, 3),
    ],
)
def test_sql_interleaving(runs, name, worker, peer, lost, head, revision_delta, marker):
    for run in runs:
        by_name = {g.condition: g for g in run.groups}
        traces = by_name[name].traces
        assert len(traces) == run.orders
        assert len({t.observed.latest.ticket.incident for t in traces}) == run.orders
        for t, ref in zip(traces, by_name["steady"].traces, strict=True):
            assert (t.worker_writes, t.peer_writes) == (worker, peer)
            assert t.direct == (None if lost else t.observed)
            assert t.calls == ("fetch", "read", "close") + (("lookup",) if lost else ())
            row = t.observed
            assert row.latest.ticket == ref.observed.latest.ticket
            assert row.latest.action == ("hold" if head == 4 else "recorded")
            assert (row.through, row.closed_at) == (head, marker)
            proof = ref.observed.proof
            assert row.proof == replace(
                proof, state=replace(proof.state, revision=proof.state.revision + revision_delta)
            )


@pytest.mark.parametrize(
    "changed",
    [
        replace(GUARD, ticket=replace(TICKET, incident="f" * 64)),
        replace(GUARD, ticket=replace(TICKET, evidence="a" * 64)),
        replace(GUARD, ticket=replace(TICKET, reason="occupied")),
        replace(GUARD, ticket=replace(TICKET, retries=0)),
        replace(GUARD, through=2),
        replace(GUARD, binding="b" * 64),
        replace(GUARD, owner="e" * 64),
        replace(GUARD, revision=GUARD.revision + 1),
    ],
)
def test_conditional_update_rejects_mismatched_field(changed):
    with projection() as db:
        db.seed(GUARD)
        before = db.lookup(TICKET.incident)
        assert db.close(changed)[1] == 0
        assert db.lookup(TICKET.incident) == before


def test_reopened_same_current_seq_rejects_completion():
    with projection() as db:
        db.seed(GUARD)
        db.change(TICKET.incident, reopen=True)
        row, count = db.close(replace(GUARD, through=4))
        assert count == 0 and row.closed_at is None and row.latest.action == "hold"


@pytest.mark.parametrize("peer_first", [False, True])
def test_only_one_marker_across_connections(peer_first):
    with projection() as db:
        assert len({id(db.actor), id(db.other), id(db.observer)}) == 3
        db.seed(GUARD)
        before = db.lookup(TICKET.incident)
        assert db.close(GUARD, rollback=True) == (before, 0)
        closed = replace(before, closed_at=3)
        assert db.close(GUARD, peer=peer_first) == (closed, 1)
        assert db.close(GUARD, peer=not peer_first) == (closed, 0)
        assert db.lookup(TICKET.incident) == closed


def test_store_removed_on_exception():
    with pytest.raises(RuntimeError, match="fixture"):
        with projection() as db:
            db.seed(GUARD)
            raise RuntimeError("fixture")
    with projection() as other:
        assert other.lookup(TICKET.incident) is None


def test_reject_unverified_completion():
    with pytest.raises(ValueError, match="순서"):
        trial.replay(finalize=lambda *args: trial.EXPECTED["base"])
