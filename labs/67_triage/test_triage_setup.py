"""Check the fixtures and compare the submitted replay with PostgreSQL in CI."""

import os
import re
from collections import Counter
from dataclasses import fields, replace

import pytest

from rule_replay.experiments import deferred_report, reconcile_pg
from rule_replay.experiments import triage_trial as trial
from rule_replay.experiments.reconcile_inputs import Decision
from rule_replay.experiments.reconcile_trial import Script
from rule_replay.experiments.reservation_inputs import State
from rule_replay.experiments.triage import recover_once
from rule_replay.experiments.triage_inputs import (
    Outcome,
    Proof,
    Review,
    validate_proof,
    validate_review,
)

ITEM = trial.example()
PROOF = Proof(ITEM.intent.binding, "primary", State(8, ITEM.intent.key))


@pytest.mark.parametrize(("model", "n"), [("0.5B", 1), ("1.5B", 10)])
def test_only_unresolved_base_rows_and_separate_controls(model, n):
    batch = trial.requests(model)
    assert len(batch) == n
    rows = trial.run(batch, Script())
    assert all(row.result is None and not row.errors for row in rows)
    base = [r for r in rows if r.condition == "base"]
    controls = [r for r in rows if r.condition != "base"]
    assert len(base) == 8 * n and len(controls) == 12 * n
    assert Counter(r.prior_reason for r in base) == {
        "occupied": 2 * n,
        "changed": 2 * n,
        "locked": n,
        "exhausted": n,
        "unverified": n,
        "missing": n,
    }
    assert sum(r.retries for r in base) == 2 * n
    assert sum(r.writes for r in base) == sum(r.saved for r in base) == n
    assert [r.calls for r in base if r.calls] == [("claim", "read")] * n
    assert all(r.prior_reason == "locked" and not r.retries for r in controls)
    assert sum(r.writes for r in controls) == 5 * n
    assert sum(r.saved for r in controls) == 6 * n
    assert sum("read" in r.calls for r in controls) == 11 * n
    url = os.getenv("DATABASE_URL", "")
    if os.getenv("GITHUB_ACTIONS") == "true" and url.startswith("postgresql"):
        match = re.fullmatch(r"postgresql\+psycopg://ci@127\.0\.0\.1:(\d+)/replay_test", url)
        assert match, "Expected the dedicated local CI service"
        with reconcile_pg.sandbox(int(match[1])) as pg:
            assert pg.first.info.server_version // 10000 == 17
            assert trial.run(batch, pg) == rows
            submitted = trial.run(batch, pg, recover_once)
            assert submitted == trial.run(batch, Script(), recover_once)
            assert all(not row.errors for row in submitted)


@pytest.fixture(scope="module")
def example_rows():
    return trial.run((ITEM.intent,), Script())


@pytest.mark.parametrize(
    ("condition", "reply", "writes", "saved"),
    [
        ("held", "locked", 0, False),
        ("same", False, 0, True),
        ("rival", False, 0, False),
        ("old-key", False, 0, False),
        ("advanced", False, 0, False),
        ("missing", False, 0, False),
        ("lost-commit", "timeout", 1, True),
        ("lost-rollback", "timeout", 0, False),
        ("read-timeout", True, 1, True),
        ("read-locked", True, 1, True),
        ("replica", True, 1, True),
        ("swapped", True, 1, True),
    ],
)
def test_control_effects(example_rows, condition, reply, writes, saved):
    (row,) = (r for r in example_rows if r.condition == condition)
    assert (row.reply, row.writes, row.saved) == (reply, writes, saved)
    assert row.calls == (("claim",) if condition == "held" else ("claim", "read"))


def test_released_and_held_locks_do_not_share_a_transaction(example_rows):
    locked = [r for r in example_rows if r.prior_reason == "locked"]
    assert len(locked) == 13
    assert locked[0].condition == "base" and locked[0].reply is True
    assert locked[1].reply == "locked" and locked[1].writes == 0


def test_no_oracle_in_review_or_proof():
    assert [x.name for x in fields(Review)] == ["intent", "prior", "retries"]
    assert [x.name for x in fields(Proof)] == ["binding", "source", "state"]


def test_changed_predecessor_refused(monkeypatch):
    monkeypatch.setattr(deferred_report, "FINGERPRINT", "stale")
    with pytest.raises(ValueError):
        trial.requests("0.5B")


@pytest.mark.parametrize("batch", [(), (ITEM.intent, ITEM.intent)])
def test_empty_or_duplicate_inputs(batch):
    with pytest.raises(ValueError):
        trial.run(batch, Script())


@pytest.mark.parametrize("retries", [True, False, -1, 2, 0.0, "1", None])
def test_bad_retry_count(retries):
    with pytest.raises(ValueError):
        validate_review(replace(ITEM, retries=retries))


@pytest.mark.parametrize(
    "prior",
    [
        None,
        Decision("review", "timeout"),
        Decision("confirm", "matched"),
        Decision("retry", "available"),
        Decision("review", "unknown"),
    ],
)
def test_only_remaining_reasons(prior):
    with pytest.raises(ValueError):
        validate_review(replace(ITEM, prior=prior))


@pytest.mark.parametrize(
    "patch",
    [
        {"source": "other"},
        {"binding": None},
        {"binding": "Z" * 64},
        {"binding": "a" * 63},
        {"state": State(0, None)},
        {"state": False},
    ],
)
def test_invalid_evidence(patch):
    with pytest.raises(ValueError):
        validate_proof(replace(PROOF, **patch))


def test_no_claim_when_budget_spent():
    with pytest.raises(ValueError, match="접수 한도"):
        trial.run((ITEM.intent,), Script(), lambda review, claim, read: claim())


def test_constant_verdict_cannot_bypass_io():
    rows = trial.run((ITEM.intent,), Script(), lambda *args: Outcome("confirm", "matched"))
    (row,) = (r for r in rows if r.scenario == "in-flight" and r.condition == "base")
    assert "calls" in row.errors and "state" in row.errors and "writes" in row.errors
