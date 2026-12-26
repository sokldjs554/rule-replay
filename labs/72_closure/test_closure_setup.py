"""Verify the independent histories and replay plumbing with integrated closure checks."""

import os
import re
from collections import Counter
from dataclasses import replace

import pytest
from closure_demo import check, run

from rule_replay.experiments import handoff_closure_report, reconcile_pg, reconcile_trial
from rule_replay.experiments import handoff_closure_trial as trial
from rule_replay.experiments.handoff import audit_resolution
from rule_replay.experiments.handoff_closure_inputs import (
    Finding,
    History,
    Outcome,
    Summary,
    Update,
    validate_history,
    validate_incident,
    validate_outcome,
)
from rule_replay.experiments.handoff_inputs import Notice, ticket_for
from rule_replay.experiments.handoff_trial import example


@pytest.fixture(scope="module")
def batches():
    return trial.replay()


def test_postgres_matches_memory(batches):
    assert tuple((b.model, b.orders, len(b.roster)) for b in batches) == (
        ("0.5B", 1, 7),
        ("1.5B", 10, 70),
    )
    url = os.getenv("DATABASE_URL", "")
    if os.getenv("GITHUB_ACTIONS") == "true" and url.startswith("postgresql"):
        match = re.fullmatch(r"postgresql\+psycopg://ci@127\.0\.0\.1:(\d+)/replay_test", url)
        assert match, "Only the dedicated loopback CI service is allowed"
        with reconcile_pg.sandbox(int(match[1])) as pg:
            assert pg.actor.info.server_version // 10000 == 17
            actual = trial.replay(pg)
            assert actual == batches
            assert handoff_closure_report.project(actual) == handoff_closure_report.project(
                batches
            )
            assert pg.observer.execute(
                "SELECT count(*) FROM pg_trigger WHERE tgrelid=%s::regclass AND tgname='capture_70'",
                (pg.table.as_string(pg.observer),),
            ).fetchone() == (0,)


@pytest.mark.parametrize("index", [0, 1])
def test_cohort_is_fixed(batches, index):
    batch = batches[index]
    assert batch.privacy == batch.forbidden_write == "ok"
    assert tuple(batch.groups) == trial.CONDITIONS
    assert len(set(batch.roster)) == batch.assessment.pending == 7 * batch.orders
    for key, updates, writes, claims in (
        ("base", 0, 0, 0),
        ("late", 3, 1, 1),
        ("reopened", 3, 1, 1),
        ("gap", 2, 1, 0),
        ("conflict", 3, 1, 0),
        ("reported", 7, 0, 7),
    ):
        rows = batch.groups[key]
        assert tuple(s.history.event.incident for s in rows) == batch.roster[::-1]
        assert sum(len(s.history.updates) for s in rows) == updates * batch.orders
        assert sum(s.late_writes for s in rows) == writes * batch.orders
        assert sum(s.claimed for s in rows) == claims * batch.orders
        assert Counter(s.scenario for s in rows) == {
            k: batch.orders for k in trial.handoff_trial.REPORTED
        }


def test_control_same_snapshot_different_delivery(batches):
    for b in batches:
        for base, late, reopened, gap, conflict, reported in zip(*b.groups.values(), strict=True):
            assert base.history.through == 0 and base.history.updates == ()
            assert base.proof == reported.proof
            assert late.proof == reopened.proof == gap.proof == conflict.proof
            if base.scenario != "lost-rollback":
                assert base == late == reopened == gap == conflict
                continue
            intent = base.history.event.intent
            assert base.proof.state == reconcile_trial.snapshot(intent, "rollback")
            assert late.proof.state == reconcile_trial.snapshot(intent, "commit")
            assert late.proof.binding == intent.binding
            assert late.history.updates[0] == late.history.updates[2]
            assert reopened.history.updates[1] == reopened.history.updates[2]
            assert [(x.seq, x.notice.action) for x in late.history.updates] == [
                (2, "recorded"),
                (1, "hold"),
                (2, "recorded"),
            ]
            assert reopened.history.updates[0].notice.action == "hold"
            assert [x.seq for x in gap.history.updates] == [3, 1]
            assert conflict.history.updates[1].notice != conflict.history.updates[2].notice


def test_independent_db_observations_against_lab68(batches):
    for b in batches:
        for s in b.groups["reported"]:
            (notice,) = s.history.updates
            result = audit_resolution(s.history.event, notice.notice, lambda proof=s.proof: proof)
            assert result.status == "disputed"
            assert result.reason == trial.handoff_trial.REPORTED[s.scenario].expected.reason
        for s in b.groups["late"]:
            if s.late_writes:
                assert (
                    audit_resolution(
                        s.history.event, s.history.updates[0].notice, lambda proof=s.proof: proof
                    ).status
                    == "resolved"
                )


def test_gate_precedence_and_isolation(batches):
    for b in batches:
        for key, total in trial.totals(b.orders).items():
            decision = trial.review(b, total)
            assert decision.status == ("block" if key in ("reopened", "reported") else "hold")
            assert {"incomplete", "policy", "sample", "interval", "approval"} <= set(
                decision.reasons
            )
        n = len(b.roster)
        full = Summary(n, n, 0, 0, 0, 0, True, "ok")
        clean = trial.review(b, full)
        assert clean.status == "hold" and "incomplete" not in clean.reasons
        for bad in (
            replace(b, privacy="violation"),
            replace(b, forbidden_write="violation"),
            replace(b, assessment=replace(b.assessment, false_completion="violation")),
        ):
            assert trial.review(bad, full).status == "block"
        with pytest.raises(ValueError):
            trial.review(b, replace(full, cases=n - 1))


def test_preview_no_keys_or_results(batches, capsys):
    run(batches, False)
    text = capsys.readouterr().out + repr(batches)
    assert "기준 이관 70" in text and "합성 심사" not in text
    assert not re.search("[0-9a-f]{64}", text)


def test_grader_rejects_wrong_reads_or_counts(batches):
    small = batches[0]
    waiting = Finding("pending", "waiting")
    with pytest.raises(ValueError, match="조회"):
        check(small, "base", lambda history, read: read() and waiting, lambda *args: None)
    with pytest.raises(ValueError, match="집계"):
        check(small, "base", lambda history, read: waiting, lambda *args: None)


E = example()
U = Update(1, Notice(ticket_for(E), "recorded"))


@pytest.mark.parametrize(
    "bad",
    [
        None,
        History(None, 0, ()),
        History(E, True, ()),
        History(E, -1, ()),
        History(E, 0, []),
        History(E, 1, (None,)),
        History(E, 1, (replace(U, seq=0),)),
        History(E, 1, (replace(U, seq=True),)),
        History(E, 1, (replace(U, notice=None),)),
        History(E, 1, (replace(U, notice=replace(U.notice, action="other")),)),
    ],
)
def test_invalid_history(bad):
    with pytest.raises(ValueError):
        validate_history(bad)


@pytest.mark.parametrize(
    "bad",
    [
        None,
        Outcome("x", True, "pending"),
        Outcome(E.incident, 1, "resolved"),
        Outcome(E.incident, False, "other"),
    ],
)
def test_invalid_outcome(bad):
    with pytest.raises(ValueError):
        validate_outcome(bad)


def test_valid_transport_preserves_ambiguous_evidence():
    validate_incident(E.incident)
    validate_outcome(Outcome(E.incident, True, "unknown"))
    for last in (None, 0, 1, 10**12):
        validate_history(
            History(E, last, (U, U, replace(U, notice=replace(U.notice, action="hold"))))
        )
