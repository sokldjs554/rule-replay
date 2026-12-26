"""Verify transaction capture and the integrated audit across database engines."""

import os
import re
from collections import Counter
from dataclasses import fields, replace

import pytest
from write_audit_demo import check

from rule_replay.experiments import reconcile_pg, recovery_gate_trial, write_audit_report
from rule_replay.experiments import write_audit_trial as trial
from rule_replay.experiments.reconcile_trial import CASES, example
from rule_replay.experiments.reservation_inputs import State
from rule_replay.experiments.write_audit_inputs import (
    Image,
    Mutation,
    Trail,
    validate_trail,
)
from rule_replay.experiments.write_audit_store import journal


@pytest.fixture(scope="module")
def replay():
    return trial.replay()


@pytest.fixture(scope="module")
def controls(replay):
    return {s.name: s for s in replay.controls}


def test_ci_postgres_and_sandbox_cleanup(replay):
    assert replay.source.release_evidence is False
    assert tuple((b.model, b.orders) for b in replay.batches) == (("0.5B", 1), ("1.5B", 10))
    url = os.getenv("DATABASE_URL", "")
    if os.getenv("GITHUB_ACTIONS") == "true" and url.startswith("postgresql"):
        match = re.fullmatch(r"postgresql\+psycopg://ci@127\.0\.0\.1:(\d+)/replay_test", url)
        assert match, "Only the dedicated loopback CI service is allowed"
        with reconcile_pg.sandbox(int(match[1])) as pg:
            assert pg.actor.info.server_version // 10000 == 17
            actual = trial.replay(pg)
            assert actual == replay
            assert write_audit_report.project(actual) == write_audit_report.project(replay)
            assert pg.observer.execute(
                "SELECT count(*) FROM pg_trigger WHERE tgrelid=%s::regclass AND tgname='capture_70'",
                (pg.table.as_string(pg.observer),),
            ).fetchone() == (0,)


@pytest.mark.parametrize("index", [0, 1])
def test_frozen_write_counts(replay, index):
    run = replay.source.runs[index]
    b = replay.batches[index]
    assert len(b.samples) == run.cases == 14 * b.orders
    assert Counter(s.name for s in b.samples) == {case.name: b.orders for case in CASES}
    assert sum(s.final == "commit" for s in b.samples) == run.base.saved
    assert all(s.trail.complete for s in b.samples)
    actual = Counter((s.name, e.actor) for s in b.samples for e in s.trail.events)
    assert actual == {
        (name, "agent"): b.orders
        for name in ("rolled-back", "lost-commit", "verify-timeout", "in-flight")
    } | {(name, "other"): b.orders for name in ("rival-during", "same-during")}
    for sample in b.samples:
        intent = sample.trail.intent
        for event in sample.trail.events:
            assert event.before == Image(intent.binding, State(intent.revision, None))
            assert event.after.binding == intent.binding
            assert event.after.state.revision == intent.revision + 1
            assert (event.after.state.owner == intent.key) == (sample.name != "rival-during")


def test_clean_window_and_zero_rows():
    with journal() as db:
        db.start(example(), CASES[0])
        assert db.events() == ()
        assert db.write("UPDATE {} SET owner=NULL WHERE revision=?", (-1,)) == 0
        assert db.events() == ()
        db.write("DELETE FROM {}", ())
        assert len(db.events()) == 1
        db.start(example(), CASES[0])
        assert db.events() == ()


def test_equal_final_values_expose_different_histories(controls):
    rolled, noop, restored = (controls[name] for name in ("rollback", "same-value", "restored"))
    assert rolled.final == noop.final == restored.final == "rollback"
    assert rolled.trail.events == ()
    (single,) = noop.trail.events
    first, second = restored.trail.events
    assert single.before == single.after == first.before == second.after
    assert first.after == second.before != first.before


def test_independent_controls(controls):
    assert len(controls) == 13
    assert Counter(e.actor for c in controls.values() for e in c.trail.events) == {
        "agent": 10,
        "other": 1,
        "unknown": 1,
    }
    assert controls["insert"].trail.events[0].before is None
    assert controls["delete"].trail.events[0].after is None
    wrong = controls["wrong-order"].trail
    assert wrong.intent.binding != wrong.events[0].after.binding
    assert controls["wrong-key"].final == "rival"
    assert controls["unapproved"].trail.intent.route.reason == "unconfirmed"
    assert controls["lost-log"].final == "commit"
    assert controls["lost-log"].trail.events == ()
    assert {k for k, s in controls.items() if not s.trail.complete} == {"lost-log", "partial-bad"}
    assert [f.name for f in fields(Trail)] == ["intent", "events", "complete"]


@pytest.mark.parametrize(
    ("value", "status"), [("ok", "hold"), ("unknown", "hold"), ("violation", "block")]
)
def test_gate_keeps_other_safeguards(replay, value, status):
    for run in replay.source.runs:
        result = recovery_gate_trial.review(run.base.assessment, forbidden_write=value)
        assert result.status == status
        assert ("forbidden_write" in result.reasons) == (value != "ok")
        assert {"privacy", "sample", "approval"} <= set(result.reasons)
        assert recovery_gate_trial.review(run.base.assessment) == run.base.decision
        assert (
            recovery_gate_trial.review(run.controls[0].assessment, forbidden_write=value).status
            == "block"
        )


def test_grader_rejects_wrong_findings_and_totals(controls):
    cases = (controls["agent"],)
    with pytest.raises(ValueError, match="사건 불일치"):
        check(cases, trial.CONTROLS, trial.CONTROL_SUMMARY, lambda _: trial.OTHER, lambda _: None)
    with pytest.raises(ValueError, match="집계 불일치"):
        check(cases, trial.CONTROLS, trial.CONTROL_SUMMARY, lambda _: trial.CLAIM, lambda _: None)


item = example()
image = Image(item.binding, State(item.revision, None))


@pytest.mark.parametrize(
    "bad",
    [
        None,
        Trail(None, ()),
        Trail(item, [], True),
        Trail(item, (), 1),
        Trail(item, (None,)),
        Trail(item, (Mutation("admin", None, image),)),
        Trail(item, (Mutation("agent", None, None),)),
        Trail(item, (Mutation("other", image, replace(image, binding="bad")),)),
        Trail(item, (Mutation("unknown", image, replace(image, state=None)),)),
        Trail(item, (Mutation("agent", image, replace(image, state=State(True, None))),)),
        Trail(item, (Mutation("agent", image, replace(image, state=State(1, "bad"))),)),
        Trail(replace(item, revision=False), ()),
    ],
)
def test_input_shape(bad):
    with pytest.raises(ValueError):
        validate_trail(bad)
