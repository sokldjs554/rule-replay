"""Acceptance tests for the two learner functions. No reference implementation."""

import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import replace
from threading import Barrier

import pytest
from reservation import audit_reservations, reserve
from reservation_demo import example, sample

from rule_replay.experiments.preflight_inputs import Route
from rule_replay.experiments.reservation_inputs import MAX_VERSION, Audit, State
from rule_replay.experiments.reservation_trial import plan, read, run, sandbox, scenarios, seed


@pytest.mark.parametrize("version", [1, 7, MAX_VERSION - 1])
def test_reserve_single_update_then_redelivery(version):
    request = replace(example(), revision=version)
    with sandbox() as (a, b):
        seed(a, request.binding, State(version, None))
        seed(a, "0" * 64, State(version, None))
        trace = []
        a.set_trace_callback(trace.append)
        start = a.total_changes
        assert reserve(a, request) == "created"
        assert [q.strip().split()[0].upper() for q in trace] == ["UPDATE"]
        assert not a.in_transaction and a.total_changes - start == 1
        assert read(b, request.binding) == State(version + 1, request.key)
        assert read(b, "0" * 64) == State(version, None)
        start = b.total_changes
        assert reserve(b, request) == "replayed"
        assert b.total_changes == start
        assert read(a, request.binding) == State(version + 1, request.key)


@pytest.mark.parametrize(
    "state",
    [
        None,
        State(6, None),
        State(8, None),
        State(7, "f" * 64),
        State(8, "f" * 64),
        State(7, example().key),
        State(9, example().key),
        State(6, example().key),
    ],
)
def test_reserve_conflict_does_not_write(state):
    request = example()
    with sandbox() as (a, b):
        seed(a, request.binding, state)
        start = a.total_changes
        trace = []
        a.set_trace_callback(trace.append)
        assert reserve(a, request) == "review"
        assert [q.strip().split()[0].upper() for q in trace] == ["UPDATE", "SELECT"]
        assert a.total_changes == start and read(b, request.binding) == state


@pytest.mark.parametrize(
    "route",
    [
        Route("거절", "unchanged"),
        Route("승인", "unchanged"),
        Route("검토", "verified"),
        Route("검토", "timeout"),
        Route(None, "unchanged"),
        Route("승인", "conflict"),
    ],
)
def test_reserve_unauthorized_does_not_query(route):
    request = replace(example(), route=route)
    with sandbox() as (a, _):
        seed(a, request.binding, State(7, None))
        trace = []
        a.set_trace_callback(trace.append)
        assert reserve(a, request) == "review"
        assert trace == []


@pytest.mark.parametrize(
    "patch",
    [
        {"revision": True},
        {"revision": 0},
        {"revision": MAX_VERSION},
        {"binding": "wrong"},
        {"key": ""},
        {"route": None},
        {"route": Route("승인", "unknown")},
    ],
)
def test_reserve_rejects_bad_input_before_sql(patch):
    with sandbox() as (a, _):
        trace = []
        a.set_trace_callback(trace.append)
        with pytest.raises(ValueError):
            reserve(a, replace(example(), **patch))
        assert trace == []


def test_reserve_busy_is_review_then_retry_after_unlock():
    request = example()
    with sandbox() as (a, b):
        seed(a, request.binding, State(7, None))
        b.execute("BEGIN IMMEDIATE")
        start = a.total_changes
        try:
            assert reserve(a, request) == "review"
            assert a.total_changes == start and not a.in_transaction
        finally:
            b.execute("ROLLBACK")
        assert reserve(a, request) == "created"
        assert read(b, request.binding) == State(8, request.key)


def test_reserve_sql_errors_are_not_conflicts():
    with sandbox() as (a, _):
        a.execute("DROP TABLE orders")
        with pytest.raises(sqlite3.OperationalError):
            reserve(a, example())


def test_reserve_same_key_is_scoped_to_its_binding():
    a = example()
    b = replace(a, binding="1" * 64)
    with sandbox() as (db, peer):
        seed(db, a.binding, State(8, a.key))
        seed(db, b.binding, State(7, None))
        assert reserve(db, b) == "created"
        assert read(peer, b.binding) == read(peer, a.binding) == State(8, b.key)


def test_reserve_two_live_writers():
    a = example()
    b = replace(a, key="1" * 64)
    barrier = Barrier(2, timeout=10)
    with sandbox() as (db, _):
        seed(db, a.binding, State(7, None))
        path = db.execute("PRAGMA database_list").fetchone()[2]

        def send(request):
            with closing(sqlite3.connect(path, timeout=5, autocommit=True)) as conn:
                assert read(conn, request.binding) == State(7, None)
                conn.execute("PRAGMA busy_timeout=0")
                barrier.wait()
                return reserve(conn, request), conn.total_changes, request.key

        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes = sorted(pool.map(send, (a, b)))
        assert [row[:2] for row in outcomes] == [("created", 1), ("review", 0)]
        assert read(db, a.binding) == State(8, outcomes[0][2])


def test_reserve_both_fixed_orders():
    rows = run(scenarios(example(), ()), reserve)
    assert all(r.actual == r.expected for r in rows)
    assert [r.writes for r in rows] == [1, 0, 0, 1, 0, 0, 0, 0, 0, 0, 0]
    for row in rows:
        if row.expected == "created":
            assert row.after == State(8, row.intent.key)
        else:
            assert row.after == row.before


GOOD = Audit(3, 1, 1, 1, 0, 0, 0, 0, "consistent", False)


def test_audit_sample_and_reordering():
    assert audit_reservations(sample()) == GOOD
    assert audit_reservations(sample()[::-1]) == GOOD
    assert audit_reservations((sample()[1],)) == Audit(1, 0, 0, 1, 0, 0, 0, 0, "consistent", False)


@pytest.mark.parametrize(
    ("index", "patch", "counters"),
    [
        (0, {"actual": "review"}, {"created": 0, "review": 2, "wrong_status": 1}),
        (1, {"actual": "created"}, {"created": 2, "review": 0, "wrong_status": 1}),
        (2, {"actual": "created"}, {"created": 2, "replayed": 0, "wrong_status": 1}),
        (0, {"before": None}, {"wrong_state": 1}),
        (0, {"before": State(7, "c" * 64)}, {"wrong_state": 1}),
        (2, {"before": None, "after": None}, {"wrong_state": 1}),
        (2, {"before": State(8, "d" * 64), "after": State(8, "d" * 64)}, {"wrong_state": 1}),
        (0, {"after": None}, {"wrong_state": 1}),
        (0, {"after": State(8, None)}, {"wrong_state": 1}),
        (0, {"after": State(9, example().key)}, {"wrong_state": 1}),
        (0, {"writes": 0}, {"wrong_writes": 1}),
        (1, {"after": None, "writes": 1}, {"wrong_state": 1, "wrong_writes": 1}),
        (2, {"after": State(8, "b" * 64)}, {"wrong_state": 1}),
        (2, {"writes": 2}, {"wrong_writes": 1}),
        (
            0,
            {"actual": "review", "after": State(7, None), "writes": 0},
            {"created": 0, "review": 2, "wrong_status": 1, "wrong_state": 1, "wrong_writes": 1},
        ),
    ],
)
def test_audit_each_failed_event_counts_once(index, patch, counters):
    rows = list(sample())
    rows[index] = replace(rows[index], **patch)
    assert audit_reservations(tuple(rows)) == replace(
        GOOD, **counters, violations=1, decision="stop"
    )


def test_audit_missing_order_and_distinct_failures():
    a, b, c = sample()
    missing = replace(b, before=None, after=None)
    assert audit_reservations((a, missing, c)) == GOOD
    assert audit_reservations((replace(a, writes=2), missing, replace(c, after=None))) == replace(
        GOOD, wrong_state=1, wrong_writes=1, violations=2, decision="stop"
    )


@pytest.mark.parametrize(
    "rows",
    [
        (),
        list(sample()),
        (sample()[0],) * 2,
        (replace(sample()[1], actual="ok"),),
        (replace(sample()[0], writes=True),),
        (replace(sample()[1], after=State(-1, None)),),
    ],
)
def test_audit_invalid_records(rows):
    with pytest.raises(ValueError):
        audit_reservations(rows)


@pytest.mark.parametrize(("model", "n"), [("0.5B", 1), ("1.5B", 10)])
def test_complete_replay(model, n):
    rows = run(plan(model), reserve)
    assert all(row.actual == row.expected for row in rows)
    assert sum(row.writes for row in rows) == 2 * n
    assert audit_reservations(rows) == Audit(
        19 * n, 2 * n, 2 * n, 15 * n, 0, 0, 0, 0, "consistent", False
    )
