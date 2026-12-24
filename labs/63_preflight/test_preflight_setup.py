"""CI exercises all plumbing without supplying an answer to the routing exercise."""

import sqlite3
from dataclasses import fields, replace
from datetime import timedelta

import pytest
from preflight_demo import demo, example, trial

from rule_replay.experiments import boundary_trial, switch_trial
from rule_replay.experiments import preflight_trial as sandbox
from rule_replay.experiments.corroboration import rebuild_window
from rule_replay.experiments.preflight_inputs import (
    FAULTS,
    First,
    Route,
    Run,
    Usage,
    validate_first,
    validate_snapshot,
    validate_trials,
)


@pytest.fixture(scope="module", params=["0.5B", "1.5B"])
def cohort(request):
    return request.param, sandbox.cases(request.param)


def test_usage_from_complete_runs(cohort):
    model, batch = cohort
    assert len(batch) == len({c.first.binding for c in batch}) == 32
    usage = [c.retry for c in batch if c.retry]
    expected = (1, 243, 6) if model == "0.5B" else (10, 2377, 60)
    assert (
        len(usage),
        sum(u.input_tokens for u in usage),
        sum(u.output_tokens for u in usage),
    ) == expected
    assert sum(c.expected == "승인" for c in batch) == 16
    assert all(c.baseline == c.expected for c in batch)
    assert all(c.first.facts == rebuild_window(c.snapshot.source) for c in batch)


def test_ledger_is_query_only_and_transient(cohort):
    _, batch = cohort
    with sandbox.ledger(batch) as db:
        assert db.execute("PRAGMA query_only").fetchone() == (1,)
        with pytest.raises(sqlite3.OperationalError):
            db.execute("UPDATE orders SET scenario='unexpected'")
        for case in batch:
            assert sandbox.lookup(db, case.first.binding, None) == case.snapshot
    with pytest.raises(sqlite3.ProgrammingError):
        db.execute("SELECT 1")


@pytest.mark.parametrize("fault", FAULTS)
def test_real_target_controls(cohort, fault):
    _, batch = cohort
    with sandbox.ledger(batch) as db:
        for c in batch:
            if not c.retry:
                continue
            key = c.first.binding
            if fault == "timeout":
                with pytest.raises(TimeoutError):
                    sandbox.lookup(db, key, fault)
                continue
            snapshot = sandbox.lookup(db, key, fault)
            if fault == "absent":
                assert snapshot is None
                continue
            assert snapshot is not None
            validate_snapshot(snapshot)
            assert snapshot != c.snapshot
            if fault == "swapped":
                assert snapshot.source.binding != key
            else:
                assert snapshot.source.binding == key
            if fault == "advanced":
                assert snapshot.revision > c.first.revision
            if fault == "duplicate":
                assert snapshot.return_open
            if fault == "uncertain":
                assert rebuild_window(snapshot.source).applicability == "uncertain"
            if fault == "drift":
                assert snapshot.source.requested == c.snapshot.source.requested - timedelta(
                    seconds=1
                )
            if fault == "late":
                assert rebuild_window(snapshot.source).elapsed == 172801
            assert sandbox.lookup(db, key, None) == c.snapshot


def test_replay_is_blind_and_records_attempts(cohort):
    model, batch = cohort
    seen = []

    def probe(first, read):
        seen.append(first)
        try:
            read()
        except TimeoutError:
            pass
        # Deliberately wrong for every row. It must still reach the scorer.
        return Route(None, "unchanged")

    rows = sandbox.replay(model, probe)
    assert {f.name for f in fields(First)} == {"binding", "revision", "facts", "original"}
    assert seen[:32] == [case.first for case in batch]
    assert len(seen) == 32 + 8 * sum(c.retry is not None for c in batch)
    for c, row in zip(batch, rows, strict=True):
        assert (row.expected, row.retry, row.baseline) == (c.expected, c.retry, c.baseline)
        assert row.observed == Run(Route(None, "unchanged"), 1)
        assert all(x.run.reads == 1 for x in row.controls)
        assert len(row.controls) == (8 if c.retry else 0)


@pytest.mark.parametrize("module", [boundary_trial, switch_trial])
def test_replay_refuses_changed_record_before_callback(monkeypatch, module):
    monkeypatch.setattr(module, "FINGERPRINT", "altered")
    with pytest.raises(ValueError):
        sandbox.replay("1.5B", lambda *_: pytest.fail("unverified capture"))


def test_no_other_model():
    with pytest.raises(ValueError):
        sandbox.cases("unknown")


def test_no_repeated_reads_even_if_exception_caught():
    first, snapshot = example()

    def twice(_, read):
        read()
        try:
            read()
        except ValueError:
            pass
        return Route(None, "missing")

    with pytest.raises(ValueError):
        sandbox.execute(twice, first, lambda: snapshot)


def test_no_delayed_reads():
    first, snapshot = example()
    pending = []

    def save(_, read):
        pending.append(read)
        return Route(None, "missing")

    assert sandbox.execute(save, first, lambda: snapshot).reads == 0
    with pytest.raises(ValueError):
        pending[0]()


def test_demo_inputs():
    first, snapshot = example()
    validate_first(first, lambda: snapshot)
    validate_snapshot(snapshot)
    assert first.facts == rebuild_window(snapshot.source)
    validate_trials(demo()[::-1])


def invalid():
    a, b = demo()
    return [
        None,
        (),
        list(demo()),
        (None,),
        (a, a),
        (a, replace(b, model="1.5B")),
        (replace(a, binding="bad"),),
        (replace(a, model="x"),),
        (replace(a, expected=None),),
        (replace(a, baseline="unknown"),),
        (replace(a, retry=Usage(True, 5)),),
        (replace(a, retry=Usage(10, 0)),),
        (replace(a, controls=a.controls[1:]),),
        (replace(a, controls=a.controls + a.controls[:1]),),
        (replace(b, controls=a.controls),),
        (replace(a, observed=replace(a.observed, reads=True)),),
        (replace(a, observed=Run(Route(None, "unknown"), 0)),),
        (replace(a, observed=Run(Route("bad", "verified"), 1)),),
        (replace(a, observed=Run(Route(None, "unchanged"), -1)),),
        (replace(a, controls=(None,)),),
    ]


@pytest.mark.parametrize("bad", invalid())
def test_reject_malformed_batch(bad):
    with pytest.raises(ValueError):
        validate_trials(bad)


def test_bad_decisions_are_still_scorable():
    a = trial()
    validate_trials((replace(a, observed=Run(Route("거절", "verified"), 2)),))
