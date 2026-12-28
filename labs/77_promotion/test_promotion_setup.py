"""Exercise SQL safeguards and the input fixtures with both SQL adapters."""

import os
import re
from dataclasses import replace

import pytest
from promotion_demo import show

from rule_replay.experiments import handoff_promotion_report, reconcile_pg
from rule_replay.experiments import handoff_promotion_trial as trial
from rule_replay.experiments.handoff_promotion_inputs import Change, bind, validate_review
from rule_replay.experiments.handoff_promotion_store import register

REVIEW, ROUTE = trial.example()
Q = REVIEW.request
CHANGE = Change(ROUTE, Q.approval, Q.now)
NEXT = replace(ROUTE, revision=2, percent=5)


@pytest.fixture(scope="module")
def cases():
    return trial.scenarios()


def test_separate_cohorts(cases, capsys):
    show(cases)
    preview = capsys.readouterr().out
    assert len(preview.splitlines()) == len(cases) == 26
    assert "1.5B stable 명단 70 종결 주장 10 심사 순번 23 승인 기록 0" in preview
    assert not re.search("[a-f0-9]{64}|reviewer|Decision|Attempt|최종 비율", preview)
    for case in cases:
        validate_review(case.review)
        e = case.review.evidence
        if case.cohort == "control":
            assert len(e.roster) == len(e.guards) == 11
        else:
            assert len(e.roster) == 7 * len(e.guards)
            assert case.review.request.approval is None
    assert len({(c.cohort, c.condition) for c in cases}) == 26
    assert len([c for c in cases if c.cohort == "control"]) == 12


def test_bound_evidence_and_independent_clock(cases):
    first = next(c.review for c in cases if c.condition == "ready")
    e, q = first.evidence, first.request
    assert q.bundle == bind(replace(e, rows=e.rows[::-1]), q).request.bundle
    assert q.bundle != bind(replace(e, cutoff=e.cutoff + 1), q).request.bundle
    assert q.bundle != bind(replace(e, rows=e.rows[:-1]), q).request.bundle
    assert q.bundle != bind(e, replace(q, privacy="unknown")).request.bundle
    validate_review(replace(first, request=replace(q, now=q.now + 1, approval=None)))


def probe(pg=None):
    for condition in ("ready", "rollback", "peer", "revoked", "deadline", "last_second"):
        with register(pg) as db:
            assert len({id(db.worker), id(db.peer), id(db.observer)}) == 3
            assert db.seed(REVIEW) == ROUTE
            if condition == "peer":
                assert db.switch(CHANGE, peer=True) == NEXT
            if condition == "revoked":
                db.revoke()
            if condition in ("deadline", "last_second"):
                db.advance_clock(86399 if condition == "deadline" else 86398)
            reply = db.switch(CHANGE, rollback=condition == "rollback")
            if condition in ("ready", "last_second"):
                assert reply == NEXT and db.writes == 1
                assert db.switch(CHANGE) is None and db.writes == 1
            else:
                assert reply is None and db.writes == 0
            if condition in ("ready", "peer", "last_second"):
                assert db.read() == NEXT
            elif condition == "revoked":
                assert db.read() == replace(ROUTE, revision=2)
            else:
                assert db.read() == ROUTE
            name = db.table
        if pg:
            assert pg.observer.execute("SELECT to_regclass(%s)", (name,)).fetchone() == (None,)


def test_sqlite_and_postgres_registers(cases):
    probe()
    url = os.getenv("DATABASE_URL", "")
    if os.getenv("GITHUB_ACTIONS") == "true" and url.startswith("postgresql"):
        match = re.fullmatch(r"postgresql\+psycopg://ci@127\.0\.0\.1:(\d+)/replay_test", url)
        assert match
        with reconcile_pg.sandbox(int(match[1])) as pg:
            probe(pg)
            pg_cases = trial.scenarios(pg)
            assert pg_cases == cases
            assert handoff_promotion_report.project(
                pg_cases, pg
            ) == handoff_promotion_report.project(cases)


@pytest.mark.parametrize(
    "changed",
    [
        replace(CHANGE, expected=replace(ROUTE, revision=2)),
        replace(CHANGE, expected=replace(ROUTE, generation=2)),
        replace(CHANGE, expected=replace(ROUTE, bundle="f" * 64)),
        replace(CHANGE, expected=replace(ROUTE, percent=5)),
        replace(CHANGE, approval=replace(Q.approval, reviewer="other")),
        replace(CHANGE, approval=replace(Q.approval, generation=2)),
        replace(CHANGE, approval=replace(Q.approval, bundle="f" * 64)),
        replace(CHANGE, approval=replace(Q.approval, approved_at=Q.now - 2)),
        replace(CHANGE, checked_at=Q.now + 1),
        replace(CHANGE, checked_at=Q.now - 2),
    ],
)
def test_atomic_predicates(changed):
    with register() as db:
        db.seed(REVIEW)
        assert db.switch(changed) is None and db.read() == ROUTE
        assert db.writes == 0


def test_reject_unverified_output(cases):
    with pytest.raises(ValueError, match="판정"):
        trial.check(cases[0], lambda *_: None)


def test_reject_attempted_write_before_decision(cases):
    def invalid(review, current, switch):
        return switch(CHANGE)

    with pytest.raises(ValueError, match="전환 호출"):
        trial.check(cases[0], invalid)
