"""Verify the SQL schedules and fixed cohort independently of the submitted functions."""

import os
import re
from dataclasses import replace

import pytest
from cutoff_demo import show

from rule_replay.experiments import handoff_cutoff_trial as trial
from rule_replay.experiments import handoff_snapshot_trial, reconcile_pg


@pytest.fixture(scope="module")
def run():
    return trial.replay()


def test_aggregate_preview(run, capsys):
    show(run)
    out = capsys.readouterr().out
    assert len(out.splitlines()) == 8
    assert "기본 이관 77 건 · 종결 근거 대조 11 건" in out
    assert "missing 심사 시각 23 첫 조회 쌍 11 재조회 쌍 10" in out
    assert not re.search("[a-f0-9]{64}|Finding|Coverage|공통 구간|합성 심사", out)


def test_original_cohort(run):
    assert [(s.model, len(s.roster)) for s in run.sources] == [("0.5B", 7), ("1.5B", 70)]
    assert len(run.guards) == len({g.binding for g in run.guards}) == 11
    keys = tuple(g.ticket.incident for g in run.guards)
    assert len(set(keys)) == 11
    assert keys[0] in run.sources[0].roster
    assert set(keys[1:]) <= set(run.sources[1].roster)
    for schedule in run.schedules.values():
        assert tuple(p.incident for p in schedule.rows) == keys[::-1]


@pytest.mark.parametrize(
    "name,cut,first,last",
    [
        ("stable", 23, (1, 2, 44, 45), (21, 22, 24, 25)),
        ("expired", 46, (1, 2, 44, 45), (21, 22, 24, 25)),
        ("split", 6, (1, 2, 4, 5), (25, 26, 28, 29)),
        ("late", 21, (1, 2, 45, 46), (22, 23, 25, 26)),
        ("aba", 24, (1, 2, 46, 47), (21, 22, 26, 27)),
        ("revised", 23, (1, 2, 45, 46), (21, 22, 25, 26)),
        ("missing", 23, (1, 2, None, None), (21, 22, 24, 25)),
    ],
)
def test_sql_sequence(run, name, cut, first, last):
    schedule = run.schedules[name]
    assert schedule.cutoff == cut
    seen = {cut}
    readings = []
    for i, (g, row) in enumerate(zip(run.guards, reversed(schedule.rows), strict=True)):
        a, b = row.first, row.last
        readings.append((a.head_at, a.order_at, b and b.order_at, b and b.head_at))
        assert a.head.latest.ticket == g.ticket and a.head.stamp == 1
        assert a.head.closed_at == a.head.through == g.through == 3
        assert a.proof.binding == g.binding and a.proof.source == "primary"
        assert a.proof.state.owner == g.owner and a.proof.state.revision == g.revision
        for tick in readings[-1]:
            if tick is not None:
                assert tick > 0 and tick not in seen
                seen.add(tick)
        if name == "missing" and i == 0:
            assert b is None
            continue
        assert a.head_at < a.order_at < b.order_at < b.head_at
        assert b.head == (replace(a.head, stamp=3) if name == "aba" and i == 0 else a.head)
        revision = g.revision + int(name == "revised" and i == 10)
        assert b.proof == replace(a.proof, state=replace(a.proof.state, revision=revision))
    assert (readings[0], readings[-1]) == (first, last)


def test_only_review_position_changes(run):
    assert run.schedules["stable"].rows == run.schedules["expired"].rows


def test_layouts_match(run):
    url = os.getenv("DATABASE_URL", "")
    if os.getenv("GITHUB_ACTIONS") == "true" and url.startswith("postgresql"):
        match = re.fullmatch(r"postgresql\+psycopg://ci@127\.0\.0\.1:(\d+)/replay_test", url)
        assert match
        with reconcile_pg.sandbox(int(match[1])) as pg:
            source = handoff_snapshot_trial.replay("postgres", pg)
            for layout in ("postgres", "sqlite-pg", "pg-sqlite"):
                assert trial.capture(source, layout, pg) == run
                for conn, table in ((pg.first, "rr75_tickets"), (pg.observer, "rr75_orders")):
                    assert conn.execute(
                        "SELECT to_regclass(%s)", ("pg_temp." + table,)
                    ).fetchone() == (None,)
    assert len(run.schedules) == 7


def test_reject_empty_submission(run):
    with pytest.raises(ValueError, match="심사 시각"):
        trial.check(run, "stable", lambda *_: None)
