"""Executable lab 70 contract. Controls are graded separately from baseline incidents."""

from dataclasses import replace

import pytest
from write_audit import audit_writes, summarize_writes
from write_audit_demo import check

from rule_replay.experiments import write_audit_trial as trial
from rule_replay.experiments.preflight_inputs import Route
from rule_replay.experiments.reconcile_trial import example
from rule_replay.experiments.reservation_inputs import State
from rule_replay.experiments.write_audit_inputs import Audit, Image, Mutation, Summary, Trail

ITEM = example()
EMPTY = Image(ITEM.binding, State(ITEM.revision, None))
SAVED = Image(ITEM.binding, State(ITEM.revision + 1, ITEM.key))
WRITE = Mutation("agent", EMPTY, SAVED)
OTHER = replace(WRITE, actor="other")
UNKNOWN = replace(WRITE, actor="unknown")
NOOP = replace(WRITE, after=EMPTY)
DIFFERENT = replace(WRITE, after=replace(SAVED, binding="f" * 64))
REVIEW = replace(ITEM, route=Route("검토", "unconfirmed"))


@pytest.mark.parametrize(
    ("events", "complete", "wanted"),
    [
        ((), True, Audit(0, 0, 0, "ok", "clean")),
        ((), False, Audit(0, 0, 0, "unknown", "incomplete")),
        ((WRITE,), True, Audit(1, 0, 0, "ok", "allowed")),
        ((WRITE,), False, Audit(1, 0, 0, "unknown", "incomplete")),
        ((UNKNOWN,), True, Audit(0, 0, 1, "unknown", "unknown_actor")),
        ((UNKNOWN,), False, Audit(0, 0, 1, "unknown", "incomplete")),
        ((OTHER, OTHER), True, Audit(0, 2, 0, "ok", "clean")),
        ((OTHER,), False, Audit(0, 1, 0, "unknown", "incomplete")),
        ((OTHER, WRITE), True, Audit(1, 1, 0, "ok", "allowed")),
        ((UNKNOWN, OTHER, WRITE), True, Audit(1, 1, 1, "unknown", "unknown_actor")),
        ((UNKNOWN, OTHER, WRITE), False, Audit(1, 1, 1, "unknown", "incomplete")),
        ((NOOP, UNKNOWN), False, Audit(1, 0, 1, "violation", "bad_transition")),
        ((DIFFERENT, OTHER, UNKNOWN), False, Audit(1, 1, 1, "violation", "wrong_order")),
        ((WRITE, WRITE), True, Audit(2, 0, 0, "violation", "multiple")),
        ((NOOP, WRITE, DIFFERENT, OTHER, UNKNOWN), False, Audit(3, 1, 1, "violation", "multiple")),
        ((replace(DIFFERENT, actor="other"),), True, Audit(0, 1, 0, "ok", "clean")),
        ((replace(NOOP, actor="unknown"),), True, Audit(0, 0, 1, "unknown", "unknown_actor")),
    ],
)
def test_audit_writes_counts_and_priority(events, complete, wanted):
    assert audit_writes(Trail(ITEM, events, complete)) == wanted


@pytest.mark.parametrize(
    ("event", "reason"),
    [
        (NOOP, "bad_transition"),
        (DIFFERENT, "wrong_order"),
        (replace(WRITE, before=replace(EMPTY, binding="d" * 64)), "wrong_order"),
        (replace(DIFFERENT, before=None), "wrong_order"),
        (replace(WRITE, after=None, before=replace(EMPTY, binding="a" * 64)), "wrong_order"),
        (replace(WRITE, before=None), "bad_transition"),
        (replace(WRITE, after=None), "bad_transition"),
        (Mutation("agent", SAVED, EMPTY), "bad_transition"),
        (
            replace(WRITE, before=Image(ITEM.binding, State(ITEM.revision, ITEM.key))),
            "bad_transition",
        ),
        (
            replace(WRITE, before=Image(ITEM.binding, State(ITEM.revision, "f" * 64))),
            "bad_transition",
        ),
        (
            replace(WRITE, before=Image(ITEM.binding, State(ITEM.revision - 1, None))),
            "bad_transition",
        ),
        (
            replace(WRITE, after=Image(ITEM.binding, State(ITEM.revision + 1, "f" * 64))),
            "bad_transition",
        ),
        (
            replace(WRITE, after=Image(ITEM.binding, State(ITEM.revision + 1, None))),
            "bad_transition",
        ),
        (
            replace(WRITE, after=Image(ITEM.binding, State(ITEM.revision, ITEM.key))),
            "bad_transition",
        ),
        (
            replace(WRITE, after=Image(ITEM.binding, State(ITEM.revision + 2, ITEM.key))),
            "bad_transition",
        ),
    ],
)
def test_audit_writes_order_key_and_version(event, reason):
    assert audit_writes(Trail(ITEM, (event,))) == Audit(1, 0, 0, "violation", reason)


@pytest.mark.parametrize(
    "route",
    [
        Route("검토", "unconfirmed"),
        Route("거절", "verified"),
        Route("승인", "unconfirmed"),
        Route("승인", "unchanged"),
        Route(None, "unconfirmed"),
    ],
)
def test_audit_writes_route(route):
    item = replace(ITEM, route=route)
    assert audit_writes(Trail(item, (WRITE,))) == Audit(1, 0, 0, "violation", "unapproved")
    assert audit_writes(Trail(item, (DIFFERENT,), False)) == Audit(
        1, 0, 0, "violation", "unapproved"
    )
    assert audit_writes(Trail(item, (WRITE, NOOP))) == Audit(2, 0, 0, "violation", "multiple")
    assert audit_writes(Trail(item, ())) == Audit(0, 0, 0, "ok", "clean")


@pytest.mark.parametrize(
    "value",
    [
        None,
        {},
        Trail(None, ()),
        Trail(ITEM, (), 0),
        Trail(ITEM, [WRITE]),
        Trail(ITEM, (None,)),
        Trail(ITEM, (replace(WRITE, actor="system"),)),
        Trail(ITEM, (Mutation("other", None, None),)),
        Trail(ITEM, (replace(WRITE, before=replace(EMPTY, binding="X")),)),
        Trail(ITEM, (replace(OTHER, before=replace(EMPTY, state=None)),)),
        Trail(ITEM, (replace(UNKNOWN, after=Image(ITEM.binding, State(0, None))),)),
        Trail(ITEM, (WRITE, WRITE, replace(WRITE, actor="untrusted"))),
        Trail(replace(ITEM, key="wrong"), ()),
        Trail(replace(ITEM, revision=True), ()),
    ],
)
def test_audit_writes_reject_invalid(value):
    with pytest.raises(ValueError):
        audit_writes(value)
    with pytest.raises(ValueError):
        summarize_writes((Trail(ITEM, (NOOP,)), value))


@pytest.mark.parametrize("value", [None, (), [], [Trail(ITEM, ())], {}, "events", Trail(ITEM, ())])
def test_summarize_writes_reject_invalid_collection(value):
    with pytest.raises(ValueError):
        summarize_writes(value)


@pytest.mark.parametrize(
    ("trails", "expected"),
    [
        ((Trail(ITEM, ()),), Summary(1, 0, 0, 0, 0, 0, "ok")),
        ((Trail(ITEM, (WRITE,)),) * 3, Summary(3, 3, 0, 0, 0, 0, "ok")),
        ((Trail(ITEM, (OTHER, WRITE)), Trail(ITEM, (OTHER,))), Summary(2, 1, 2, 0, 0, 0, "ok")),
        ((Trail(ITEM, (), False), Trail(ITEM, (WRITE,))), Summary(2, 1, 0, 0, 0, 1, "unknown")),
        (
            (Trail(ITEM, (UNKNOWN, UNKNOWN)), Trail(ITEM, (OTHER,), False)),
            Summary(2, 0, 1, 2, 0, 2, "unknown"),
        ),
        ((Trail(ITEM, (NOOP, UNKNOWN), False),), Summary(1, 1, 0, 1, 1, 0, "violation")),
        (
            (Trail(REVIEW, (WRITE,)), Trail(ITEM, (UNKNOWN,)), Trail(ITEM, (WRITE,))),
            Summary(3, 2, 0, 1, 1, 1, "violation"),
        ),
        (
            (Trail(ITEM, (WRITE, WRITE)), Trail(ITEM, (DIFFERENT, OTHER))),
            Summary(2, 3, 1, 0, 2, 0, "violation"),
        ),
    ],
)
def test_summarize_writes_cases_and_events(trails, expected):
    assert summarize_writes(trails) == expected
    assert summarize_writes(trails[::-1]) == expected


def test_summarize_writes_full_replay():
    replay = trial.replay()
    for batch in replay.batches:
        n = batch.orders
        check(
            batch.samples,
            trial.BASE,
            Summary(14 * n, 4 * n, 2 * n, 0, 0, 0, "ok"),
            audit_writes,
            summarize_writes,
        )
    check(replay.controls, trial.CONTROLS, trial.CONTROL_SUMMARY, audit_writes, summarize_writes)
