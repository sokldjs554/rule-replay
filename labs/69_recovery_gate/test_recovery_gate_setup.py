"""Check the fixtures and replay the published assessment on the CI database."""

import os
import re
from collections import Counter
from dataclasses import fields, replace

import pytest
from recovery_gate_demo import check

from rule_replay.experiments import handoff_report, reconcile_pg, recovery_gate_report
from rule_replay.experiments import recovery_gate_trial as trial
from rule_replay.experiments.reconcile_trial import Script
from rule_replay.experiments.recovery_gate_inputs import (
    Observed,
    Target,
    validate_observed,
    validate_target,
)
from rule_replay.experiments.recovery_gate_trial import expectations


@pytest.fixture(scope="module")
def replay():
    return trial.replay(Script())


def test_replay_and_ci_parity(replay):
    assert [(r.model, r.orders) for r in replay] == [("0.5B", 1), ("1.5B", 10)]
    assert len({r.case_id for b in replay for r in b.rows}) == 154
    url = os.getenv("DATABASE_URL", "")
    if os.getenv("GITHUB_ACTIONS") == "true" and url.startswith("postgresql"):
        match = re.fullmatch(r"postgresql\+psycopg://ci@127\.0\.0\.1:(\d+)/replay_test", url)
        assert match, "Only the dedicated loopback CI service is allowed"
        with reconcile_pg.sandbox(int(match[1])) as pg:
            assert pg.actor.info.server_version // 10000 == 17
            actual = trial.replay(pg)
            assert actual == replay
            assert recovery_gate_report.project(actual) == recovery_gate_report.project(replay)


def test_stale_source(monkeypatch):
    monkeypatch.setattr(handoff_report, "FINGERPRINT", "stale")
    with pytest.raises(ValueError):
        trial.replay(Script())


@pytest.mark.parametrize("index", [0, 1])
def test_manifest_and_final_ledger(replay, index):
    b = replay[index]
    n = b.orders
    assert len(b.rows) == len(b.targets) == 14 * n
    assert {t.case_id for t in b.targets} == {r.case_id for r in b.rows}
    assert [t.case_id for t in b.targets] != [r.case_id for r in b.rows]
    assert Counter(t.goal for t in b.targets) == {
        "retain": 4 * n,
        "recover": 3 * n,
        "handoff": 7 * n,
    }
    assert Counter((r.confirmed, r.saved, r.tickets) for r in b.rows) == {
        (True, True, 0): 7 * n,
        (False, False, 1): 7 * n,
    }
    assert all(r.scope == "base" for r in b.rows)
    for target in b.targets:
        validate_target(target)
    for row in b.rows:
        validate_observed(row)
    assert [f.name for f in fields(Observed)] == [
        "case_id",
        "confirmed",
        "saved",
        "tickets",
        "scope",
    ]


@pytest.mark.parametrize("index", [0, 1])
def test_injection_isolation_and_gate(replay, index):
    b = replay[index]
    variants = trial.variants(b)
    assert variants["base"] == b.rows
    assert all(len(rows) == len(b.rows) for rows in variants.values())
    assert sum(r.scope == "control" for r in variants["control"]) == 1
    assert len({r.case_id for r in variants["duplicate-id"]}) == len(b.rows) - 1
    for name, rows in variants.items():
        assert sum(a != b for a, b in zip(rows, variants["base"], strict=True)) == {
            "base": 0,
            "swapped": 2,
        }.get(name, 1)
    for field in ("confirmed", "saved", "tickets"):
        assert sum(getattr(r, field) for r in variants["swapped"]) == sum(
            getattr(r, field) for r in b.rows
        )
    for name, (result, status) in expectations(b.orders).items():
        decision = trial.review(result)
        assert decision.status == status
        assert "approval" in decision.reasons and "sample" in decision.reasons
        assert "incomplete" in decision.reasons
        if name == "swapped":
            assert {"required_change", "false_completion"} <= set(decision.reasons)


def test_grader_requires_distinct_assessments(replay):
    batch = replay[0]
    base = expectations(batch.orders)["base"][0]
    with pytest.raises(ValueError, match="swapped"):
        check(batch, lambda *_: base)


@pytest.mark.parametrize("value", [None, "", "  ", "X ", 3, True])
def test_invalid_identity(value):
    with pytest.raises(ValueError):
        validate_target(Target(value, "retain"))
    with pytest.raises(ValueError):
        validate_observed(Observed(value, True, True, 0))


@pytest.mark.parametrize(
    "changes",
    [
        {"confirmed": 1},
        {"saved": 0},
        {"tickets": True},
        {"tickets": -1},
        {"tickets": 1.0},
        {"scope": "unknown"},
    ],
)
def test_observation_types(changes):
    with pytest.raises(ValueError):
        validate_observed(replace(Observed("X", False, False, 1), **changes))


@pytest.mark.parametrize("index", [0, 1])
def test_grader_accepts_the_frozen_table_only(replay, index):
    batch = replay[index]
    expected = expectations(batch.orders)
    by_rows = {
        rows: expected[name][0] for name, rows in trial.variants(batch).items() if name in expected
    }
    assert len(by_rows) == 6

    def fixture(targets, rows):
        assert targets == batch.targets
        if rows not in by_rows:
            raise ValueError("invalid fixture")
        return by_rows[rows]

    check(batch, fixture)
