"""Exercise the fixtures with inert or deliberately broken probes, never the learner solution."""

import sqlite3
from collections import Counter
from dataclasses import fields, replace
from pathlib import Path

import pytest
from reservation_demo import example, sample

from rule_replay.experiments import preflight_report, reservation_trial
from rule_replay.experiments.preflight_inputs import FAULTS, Route
from rule_replay.experiments.reservation_inputs import (
    MAX_VERSION,
    Intent,
    State,
    validate_intent,
    validate_observations,
)
from rule_replay.experiments.reservation_trial import plan, read, run, sandbox, scenarios, seed


def test_observation_is_not_an_input():
    assert [f.name for f in fields(Intent)] == ["binding", "revision", "key", "route"]
    validate_observations(sample())
    validate_observations(sample()[::-1])


@pytest.mark.parametrize(("model", "n"), [("0.5B", 1), ("1.5B", 10)])
def test_frozen_cases_and_isolated_faults(model, n):
    schedule = plan(model)
    assert len(schedule) == 15 * n
    steps = [step for s in schedule for step in s.steps]
    assert len({step.intent.binding for step in steps}) == n
    assert Counter(step.expected for step in steps) == {
        "created": 2 * n,
        "review": 15 * n,
        "replayed": 2 * n,
    }
    assert sum(s.locked for s in schedule) == n
    for fault in FAULTS:
        cases = [s for s in schedule if s.name == "preflight-" + fault]
        assert len(cases) == n
        assert all(s.steps[0].intent.route.outcome == "검토" for s in cases)
    # The probe always refuses. It must not receive the expected status or scenario.
    rows = run(schedule, lambda db, intent: "review")
    assert len(rows) == 19 * n and all(r.before == r.after and r.writes == 0 for r in rows)
    assert all(r.actual == "review" for r in rows)
    assert tuple(r.expected for r in rows) == tuple(s.expected for s in steps)


def test_reject_changed_source(monkeypatch):
    monkeypatch.setattr(preflight_report, "FINGERPRINT", "invalid")
    with pytest.raises(ValueError):
        plan("1.5B")


def test_duels_start_from_same_snapshot_but_swap_winner():
    a, b, *_ = scenarios(example(), ())
    assert a.initial == b.initial == State(7, None)
    x, y, z = a.steps
    assert x.intent == z.intent == b.steps[1].intent
    assert y.intent == b.steps[0].intent == b.steps[2].intent
    assert x.intent.binding == y.intent.binding and x.intent.key != y.intent.key
    assert x.client != y.client == z.client
    assert a.steps[0].client != b.steps[0].client


def test_isolation_cleanup_and_real_lock():
    item = example()
    with sandbox() as (a, b):
        path = Path(a.execute("PRAGMA database_list").fetchone()[2])
        assert path.is_file()
        assert a.autocommit is b.autocommit is True
        assert a.execute("PRAGMA busy_timeout").fetchone()[0] == 0
        seed(a, item.binding, State(7, None))
        b.execute("BEGIN IMMEDIATE")
        assert read(a, item.binding) == State(7, None)
        with pytest.raises(sqlite3.OperationalError) as err:
            a.execute("DELETE FROM orders")
        assert err.value.sqlite_errorcode == sqlite3.SQLITE_BUSY
        b.execute("ROLLBACK")
        assert read(b, item.binding) == State(7, None)
    assert not path.exists()
    with sandbox() as (a, _):
        assert read(a, item.binding) is None


def test_probe_counts_rewriting_same_value():
    def rewrite(db, intent):
        db.execute("UPDATE orders SET owner=owner WHERE binding=?", (intent.binding,))
        return "review"

    rows = run(scenarios(example(), ())[:1], rewrite)
    assert all(r.writes == 1 and r.before == r.after for r in rows)


@pytest.mark.parametrize("sql", ["DELETE FROM orders", "BEGIN"])
def test_sandbox_rejects_collateral_changes_or_open_transaction(sql):
    def broken(db, intent):
        db.execute(sql)
        return "review"

    with pytest.raises(ValueError):
        run(scenarios(example(), ())[:1], broken)


@pytest.mark.parametrize("revision", [True, 0, -1, 1.0, MAX_VERSION, None])
def test_invalid_version(revision):
    with pytest.raises(ValueError):
        validate_intent(replace(example(), revision=revision))


@pytest.mark.parametrize("field", ["binding", "key"])
@pytest.mark.parametrize("bad", ["a" * 63, "G" * 64, None, 5])
def test_invalid_key(field, bad):
    with pytest.raises(ValueError):
        validate_intent(replace(example(), **{field: bad}))


def test_unverified_fixture():
    with pytest.raises(ValueError):
        scenarios(replace(example(), route=Route("검토", "timeout")), ())


@pytest.mark.parametrize(
    "patch",
    [
        {"event": ""},
        {"actual": "lost"},
        {"expected": None},
        {"writes": True},
        {"writes": -1},
        {"after": State(0, None)},
        {"before": State(1, "x")},
    ],
)
def test_malformed_observations(patch):
    with pytest.raises(ValueError):
        validate_observations((replace(sample()[0], **patch),))


@pytest.mark.parametrize("rows", [(), list(sample()), (sample()[0],) * 2, (None,)])
def test_invalid_batch(rows):
    with pytest.raises(ValueError):
        validate_observations(rows)


def test_plan_does_not_accept_unknown_model():
    with pytest.raises(ValueError):
        reservation_trial.plan("unknown")
