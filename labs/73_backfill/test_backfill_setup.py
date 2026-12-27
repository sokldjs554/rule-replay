"""Check the archive, captured evidence and grader without implementing the exercise."""

import os
import re
from dataclasses import replace

import pytest
from backfill_demo import run

from rule_replay.experiments import handoff_backfill_trial as trial
from rule_replay.experiments import reconcile_pg, reconcile_trial
from rule_replay.experiments.handoff_backfill_inputs import Patch
from rule_replay.experiments.handoff_backfill_store import archive
from rule_replay.experiments.handoff_closure import resolve_history
from rule_replay.experiments.handoff_closure_inputs import Finding, Update
from rule_replay.experiments.handoff_inputs import Notice, ticket_for
from rule_replay.experiments.handoff_trial import example


@pytest.fixture(scope="module")
def batches():
    return trial.replay()


def test_archive_single_snapshot_and_isolation():
    ticket = ticket_for(example())
    first = Update(1, Notice(ticket, "recorded"))
    hold = Update(2, Notice(ticket, "hold"))
    other = replace(ticket, incident="f" * 64)
    with archive() as db:
        db.append(first)
        db.append(Update(5, Notice(other, "recorded")))
        assert db.fetch(ticket.incident, (2,)) == Patch(1, ())
        db.append(hold)
        assert db.fetch(ticket.incident, (1, 2)) == Patch(2, (hold, first))
        db.append(replace(first, seq=3))
        statements = []
        db.db.set_trace_callback(statements.append)
        assert db.fetch(ticket.incident, (2,)) == Patch(3, (hold,))
        assert len(statements) == 1
        assert db.fetch("a" * 64, (1,)) == Patch(None, ())


@pytest.mark.parametrize(
    "seqs", [(), (0,), (True,), (1.0,), (1, 1), (3, 1), [2], tuple(range(1, 34))]
)
def test_bad_query(seqs):
    with archive() as db, pytest.raises(ValueError):
        db.fetch(example().incident, seqs)


def test_postgres_matches_sqlite(batches):
    assert [(b.source.model, b.source.orders) for b in batches] == [("0.5B", 1), ("1.5B", 10)]
    url = os.getenv("DATABASE_URL", "")
    if os.getenv("GITHUB_ACTIONS") == "true" and url.startswith("postgresql"):
        match = re.fullmatch(r"postgresql\+psycopg://ci@127\.0\.0\.1:(\d+)/replay_test", url)
        assert match, "Only the dedicated loopback CI service is allowed"
        with reconcile_pg.sandbox(int(match[1])) as pg:
            assert pg.observer.info.server_version // 10000 == 17
            assert trial.replay(pg) == batches
            assert pg.observer.execute(
                "SELECT to_regclass('pg_temp.rr73_reports')"
            ).fetchone() == (None,)


def test_preview_no_identifiers_or_answers(batches, capsys):
    run(batches)
    out = capsys.readouterr().out
    assert len(out.splitlines()) == 14 and "누락 사례 10" in out
    assert not re.search("[a-f0-9]{64}|Summary|Finding", out)


@pytest.mark.parametrize(
    "name,through,returned,claims",
    [
        ("base", None, 0, 0),
        ("stable", 3, 1, 1),
        ("moved", 4, 1, 1),
        ("missing", 3, 0, 0),
        ("hold", 2, 1, 0),
        ("empty", 3, 1, 1),
    ],
)
def test_frozen_inputs(batches, name, through, returned, claims):
    for batch in batches:
        rows = batch.groups[name]
        assert tuple(c.sample.history.event.incident for c in rows) == batch.source.roster[::-1]
        assert sum(c.sample.claimed for c in rows) == claims * batch.source.orders
        assert sum(c.response is not None for c in rows) == (name != "base") * batch.source.orders
        for case, base, gap in zip(
            rows, batch.source.groups["base"], batch.source.groups["gap"], strict=True
        ):
            if name == "base" or gap.scenario != "lost-rollback":
                assert case == trial.Case(base, None)
                continue
            event = gap.history.event
            expected = (Update(2, Notice(ticket_for(event), "hold")),) if returned else ()
            assert case.response == Patch(through, expected)
            sample = case.sample
            if name == "hold":
                assert sample.history.through == 2
                assert sample.history.updates == (
                    Update(1, Notice(ticket_for(event), "recorded")),
                )
            else:
                assert sample.history == gap.history
            assert sample.proof.state == reconcile_trial.snapshot(
                event.intent, "rollback" if name == "empty" else "commit"
            )
            assert sample.late_writes == int(name != "empty")
            assert resolve_history(
                sample.history, lambda: pytest.fail("unexpected read")
            ) == Finding("unknown", "gap")


def test_base_uses_previous_verifier(batches):
    for batch in batches:
        result, decision, fetches, reads = trial.check(
            batch, "base", lambda history, limit, fetch, read: resolve_history(history, read)
        )
        assert result.pending == result.cases == len(batch.source.roster)
        assert decision.status == "hold" and fetches == reads == 0


@pytest.mark.parametrize("fault", ["skip", "extra", "wrong", "reads", "order", "status"])
def test_grader_rejects_bad_access_even_with_expected_label(batches, fault):
    case = next(c for c in batches[0].groups["stable"] if c.response)

    def broken(history, limit, fetch, read):
        incident = history.event.incident
        if fault == "order":
            read()
        if fault != "skip":
            fetch(incident, (1,) if fault == "wrong" else (2,))
        if fault == "extra":
            fetch(incident, (2,))
        if fault != "order":
            read()
        if fault == "reads":
            read()
        return Finding("unknown", "gap") if fault == "status" else Finding("resolved", "matched")

    with pytest.raises(ValueError):
        trial.inspect(case, "stable", broken)
