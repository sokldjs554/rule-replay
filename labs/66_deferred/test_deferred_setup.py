"""Exercise the frozen fixtures and isolation without implementing the learner rules."""

import os
import re
from collections import Counter
from dataclasses import fields, replace

import pytest

from rule_replay.experiments import deferred_trial as trial
from rule_replay.experiments import reconcile_pg, reconcile_report
from rule_replay.experiments.deferred import verify_later
from rule_replay.experiments.deferred_inputs import (
    Evidence,
    Result,
    Ticket,
    validate_evidence,
    validate_ticket,
)
from rule_replay.experiments.reconcile_inputs import Decision
from rule_replay.experiments.reconcile_trial import CASES, Script
from rule_replay.experiments.reservation_inputs import State


@pytest.mark.parametrize(("model", "n"), [("0.5B", 1), ("1.5B", 10)])
def test_frozen_inputs_and_separate_denominators(model, n):
    batch = trial.requests(model)
    assert len(batch) == len({x.binding for x in batch}) == n
    rows = trial.run(batch, Script())
    assert all(r.result is None and not r.errors for r in rows)
    base = [r for r in rows if r.condition == "base"]
    controls = [r for r in rows if r.condition != "base"]
    assert (len(base), len(controls)) == (14 * n, 24 * n)
    assert sum(r.reads for r in base) == 2 * n
    assert sum(r.reads for r in controls) == 20 * n
    assert Counter(r.previous.action for r in base) == {"confirm": 4 * n, "review": 10 * n}
    assert {r.scenario for r in base if r.reads} == {"probe-timeout", "verify-timeout"}
    assert all(r.previous == Decision("review", "timeout") for r in controls)
    assert Counter(r.condition for r in controls) == {c.name: 2 * n for c in trial.CONTROLS}
    url = os.getenv("DATABASE_URL", "")
    if os.getenv("GITHUB_ACTIONS") == "true" and url.startswith("postgresql"):
        match = re.fullmatch(r"postgresql\+psycopg://ci@127\.0\.0\.1:(\d+)/replay_test", url)
        assert match, "Expected the dedicated local CI service"
        with reconcile_pg.sandbox(int(match[1])) as pg:
            assert pg.first.info.server_version // 10000 == 17
            assert trial.run(batch, pg) == rows
            submitted = trial.run(batch, pg, verify_later)
            assert submitted == trial.run(batch, Script(), verify_later)
            assert all(not row.errors for row in submitted)


def test_no_grading_label_in_inputs():
    assert [f.name for f in fields(Ticket)] == ["intent", "prior"]
    assert [f.name for f in fields(Evidence)] == ["binding", "source", "observed_ms", "state"]
    assert len({c.name for c in trial.CONTROLS}) == 12
    assert all(c.expected.action != "confirm" for c in trial.CONTROLS)


def test_refuse_changed_source(monkeypatch):
    monkeypatch.setattr(reconcile_report, "FINGERPRINT", "stale")
    with pytest.raises(ValueError):
        trial.requests("0.5B")


@pytest.mark.parametrize("condition", [c for c in trial.CONTROLS if c.reads], ids=lambda c: c.name)
def test_control_isolates_one_property(condition):
    ticket = trial.example()
    original = trial.receipt(ticket)
    if condition.name in ("timeout", "locked"):
        with pytest.raises(TimeoutError if condition.name == "timeout" else BlockingIOError):
            trial.inject(original, condition, ticket.intent)
    else:
        result = trial.inject(original, condition, ticket.intent)
        validate_evidence(result)
        assert (
            sum(getattr(result, f.name) != getattr(original, f.name) for f in fields(Evidence))
            == 1
        )
        if condition.name == "late":
            assert condition.elapsed_ms == 5000 and result.observed_ms == 5001
        if condition.name == "stale":
            assert result.observed_ms == condition.elapsed_ms - 1
    assert original == trial.receipt(ticket)


@pytest.mark.parametrize("condition", trial.CONTROLS[:2], ids=lambda c: c.name)
def test_no_read_during_wait_or_expiry(condition):
    with pytest.raises(ValueError):
        trial.inject(trial.receipt(trial.example()), condition, trial.example().intent)


def test_constant_answer_cannot_pass_without_reading():
    ticket = trial.example()
    result = trial.observe(
        Script(), ticket, "probe-timeout", trial.BASE, lambda *_: Result("confirm", "matched")
    )
    assert result.errors == ("reads",)


def test_second_read_fails_even_on_correct_state():
    ticket = trial.example()
    db = Script()
    db.start(ticket.intent, next(c for c in CASES if c.name == "committed"))

    def broken(item, elapsed, read):
        read()
        read()

    with pytest.raises(ValueError, match="한 번"):
        trial.observe(db, ticket, "verify-timeout", trial.BASE, broken)


def test_changed_ledger_is_detected():
    db = Script()

    def broken(*args):
        db.state = None
        return Result("keep", "unchanged")

    with pytest.raises(ValueError, match="변경"):
        trial.run((trial.example().intent,), db, broken)


@pytest.mark.parametrize("batch", [(), (trial.example().intent,) * 2])
def test_empty_or_duplicate_batch(batch):
    with pytest.raises(ValueError):
        trial.run(batch, Script())


@pytest.mark.parametrize("ms", [-1, True, False, 0.1, "500", None])
def test_bad_time(ms):
    with pytest.raises(ValueError):
        validate_ticket(trial.example(), ms)
    with pytest.raises(ValueError):
        validate_evidence(trial.receipt(trial.example(), ms))


@pytest.mark.parametrize(
    "bad",
    [
        None,
        Decision("retry", "available"),
        Decision("confirm", "timeout"),
        Decision("review", "matched"),
    ],
)
def test_invalid_prior(bad):
    with pytest.raises(ValueError):
        validate_ticket(replace(trial.example(), prior=bad), 1000)


@pytest.mark.parametrize(
    "patch",
    [{"source": "cache"}, {"binding": "x"}, {"state": State(0, None)}, {"state": State(1, "bad")}],
)
def test_reject_bad_evidence(patch):
    with pytest.raises(ValueError):
        validate_evidence(replace(trial.receipt(trial.example()), **patch))
