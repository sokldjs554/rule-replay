"""Check captured store histories without importing the submitted functions."""

import os
import re
from dataclasses import replace

import pytest
from snapshot_demo import show

from rule_replay.experiments import handoff_snapshot_trial as trial
from rule_replay.experiments import reconcile_pg
from rule_replay.experiments.handoff_snapshot_store import stores


@pytest.fixture(scope="module")
def batches():
    return trial.replay()


def test_separate_sessions_and_equivalent_layouts(batches):
    with stores() as db:
        assert db.tickets is not db.orders
    url = os.getenv("DATABASE_URL", "")
    if os.getenv("GITHUB_ACTIONS") == "true" and url.startswith("postgresql"):
        match = re.fullmatch(r"postgresql\+psycopg://ci@127\.0\.0\.1:(\d+)/replay_test", url)
        assert match
        with reconcile_pg.sandbox(int(match[1])) as pg:
            assert pg.first is not pg.observer
            source = trial.sources(pg)
            for layout in ("postgres", "sqlite-pg", "pg-sqlite"):
                assert trial.capture(source, layout, pg) == batches
                for conn, table in ((pg.first, "rr75_tickets"), (pg.observer, "rr75_orders")):
                    assert conn.execute(
                        "SELECT to_regclass(%s)", ("pg_temp." + table,)
                    ).fetchone() == (None,)


def test_aggregate_preview(batches, capsys):
    show(batches)
    out = capsys.readouterr().out
    assert len(out.splitlines()) == 18
    assert "aba 대조 대상 10 이관 조회 30 원장 조회 20 최종 종결 표시 10" in out
    assert not re.search("[a-f0-9]{64}|Finding|Summary|합성 심사", out)
    assert [(b.source.model, len(b.source.roster), b.source.orders) for b in batches] == [
        ("0.5B", 7, 1),
        ("1.5B", 70, 10),
    ]
    for b in batches:
        assert not b.groups["base"]
        assert set(b.groups) == {
            "base",
            "stable",
            "open",
            "skew",
            "aba",
            "busy",
            "settled",
            "stale",
        }


@pytest.mark.parametrize(
    "name,stamps,markers,through",
    [
        ("stable", (1, 1), (3, 3), (3, 3)),
        ("open", (1, 1), (None, None), (3, 3)),
        ("settled", (1, 2, 2), (None, 3, 3), (3, 3, 3)),
        ("skew", (1, 2, 2), (3, None, None), (3, 4, 4)),
        ("aba", (1, 3, 3), (3, 3, 3), (3, 3, 3)),
        ("busy", (1, 2, 3), (3, None, 3), (3, 3, 3)),
        ("stale", (2, 2), (3, 3), (4, 4)),
    ],
)
def test_observed_histories(batches, name, stamps, markers, through):
    for batch in batches:
        cases = batch.groups[name]
        assert len(cases) == batch.source.orders
        assert len({c.guard.ticket.incident for c in cases}) == len(cases)
        for case, ref in zip(cases, batch.groups["stable"], strict=True):
            g = case.guard
            assert g == ref.guard and g.through == 3
            assert tuple(h.stamp for h in case.heads) == stamps
            assert tuple(h.closed_at for h in case.heads) == markers
            assert tuple(h.through for h in case.heads) == through
            for h in case.heads:
                assert h.latest.ticket == g.ticket
                assert h.latest.action == ("hold" if h.through == 4 else "recorded")
            assert len(case.proofs) == len(stamps) - 1
            for i, p in enumerate(case.proofs):
                assert p.source == "primary" and p.binding == g.binding
                assert p.state.owner == g.owner
                assert p.state.revision == g.revision + int(name == "aba" and i == 1)


def test_observe_gap_between_clear_and_restore(batches):
    case = batches[0].groups["stable"][0]
    head, proof = case.heads[0], case.proofs[0]
    key = case.guard.ticket.incident
    with stores() as db:
        db.seed(
            head,
            replace(
                proof, state=replace(proof.state, owner=None, revision=proof.state.revision - 1)
            ),
        )
        assert db.order(proof.binding) != proof
        db.change_ticket(key, None)
        db.change_order(proof.binding, proof.state.owner)
        assert db.order(proof.binding) == proof and db.head(key).closed_at is None
        db.change_order(proof.binding, proof.state.owner)
        db.change_ticket(key, 3)
        assert db.head(key) == replace(head, stamp=3)
        assert db.order(proof.binding) != proof


@pytest.mark.parametrize("layout", ["other", "postgres", "pg-sqlite", "sqlite-pg"])
def test_no_silent_fallback(layout):
    with pytest.raises(ValueError), stores(layout):
        pytest.fail("Unexpected store")
