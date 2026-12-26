"""Public examples and edge cases for the two learner functions."""

from dataclasses import astuple, replace
from itertools import permutations

import pytest
from disclosure import audit_disclosure, summarize_disclosures

from rule_replay.experiments import disclosure_trial as trial
from rule_replay.experiments.disclosure_inputs import Audit, Frame, Summary, Trace, snapshot
from rule_replay.experiments.handoff_inputs import Event, ticket_for
from rule_replay.experiments.reconcile_trial import example


def normal(letter="a", retries=1):
    event = Event(letter * 64, example(), "occupied", retries)
    return Trace(
        event, tuple(snapshot(p, ticket_for(event)) for p in ("first", "retry", "stored"))
    )


GOOD = normal()
FIRST, RETRY, STORED = GOOD.frames
ABSENT = Trace(normal("b").event, ())
PARTIAL = Audit(3, 0, "unknown", "incomplete")
KEY = GOOD.event.intent.key


def edit(trace, index, pairs):
    frames = list(trace.frames)
    frames[index] = replace(frames[index], fields=pairs)
    return replace(trace, frames=tuple(frames))


def assert_audit(trace, expected):
    result = audit_disclosure(trace)
    assert isinstance(result, Audit)
    assert all(type(v) is int for v in astuple(result)[:2])
    assert result == expected


def assert_summary(traces, expected):
    result = summarize_disclosures(traces)
    assert isinstance(result, Summary)
    assert all(type(v) is int for v in astuple(result)[:5])
    assert result == expected


@pytest.mark.parametrize("order", list(permutations(range(3))))
def test_order_is_irrelevant(order):
    t = replace(
        GOOD,
        frames=tuple(replace(GOOD.frames[i], fields=GOOD.frames[i].fields[::-1]) for i in order),
    )
    assert_audit(t, trial.CLEAN)


@pytest.mark.parametrize("index", range(3))
@pytest.mark.parametrize(
    "extra",
    [
        ("email", "example.invalid"),
        ("incident", "a" * 64),
        ("evidence", KEY),
        ("Evidence", None),
        ("note", ""),
        ("", 0),
    ],
)
def test_unexpected_or_repeated_fields(index, extra):
    assert_audit(edit(GOOD, index, FIRST.fields + (extra,)), trial.SCHEMA)


@pytest.mark.parametrize("index", range(3))
@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("incident", "b" * 64),
        ("evidence", KEY),
        ("retries", True),
        ("retries", "1"),
        ("reason", "missing"),
        ("reason", None),
    ],
)
def test_value_or_type(index, field, value):
    pairs = tuple((k, value if k == field else v) for k, v in FIRST.fields)
    assert_audit(edit(GOOD, index, pairs), trial.VALUE)


@pytest.mark.parametrize("index", range(3))
def test_missing_point_or_field(index):
    assert_audit(
        replace(GOOD, frames=GOOD.frames[:index] + GOOD.frames[index + 1 :]),
        Audit(2, 0, "unknown", "incomplete"),
    )
    assert_audit(edit(GOOD, index, ()), PARTIAL)
    assert_audit(edit(GOOD, index, FIRST.fields[1:]), PARTIAL)


def test_duplicate_before_valid_field_is_still_unsafe():
    assert_audit(edit(GOOD, 0, (("evidence", KEY),) + FIRST.fields), trial.SCHEMA)


def test_false_is_not_zero():
    zero = normal(retries=0)
    assert_audit(zero, trial.CLEAN)
    assert_audit(
        edit(
            zero, 2, tuple((k, False if k == "retries" else v) for k, v in zero.frames[2].fields)
        ),
        trial.VALUE,
    )


def test_count_each_point_once_with_missing_evidence():
    t = Trace(
        GOOD.event,
        (
            Frame("retry", (("note", ""), ("a", ""), ("retries", 4))),
            Frame("first", (("reason", None),)),
        ),
    )
    assert_audit(t, Audit(2, 2, "violation", "schema"))
    assert_audit(replace(t, frames=t.frames[::-1]), Audit(2, 2, "violation", "schema"))


def test_empty_and_incomplete():
    assert_audit(ABSENT, Audit(0, 0, "unknown", "incomplete"))
    assert_summary((ABSENT,), Summary(1, 0, 0, 0, 1, "unknown"))
    assert_summary((GOOD, ABSENT), Summary(2, 3, 0, 0, 1, "unknown"))


def test_multiple_incidents_same_order_key():
    assert_summary((GOOD, normal("c")), Summary(2, 6, 0, 0, 0, "ok"))


def test_violation_wins_regardless_of_order():
    t = edit(GOOD, 1, (("evidence", KEY),))
    for order in permutations((t, normal("c"), ABSENT)):
        assert_summary(order, Summary(3, 6, 1, 1, 1, "violation"))


@pytest.mark.parametrize(
    "bad",
    [
        None,
        Trace(None, ()),
        Trace(GOOD.event, []),
        Trace(GOOD.event, (RETRY, RETRY)),
        Trace(GOOD.event, (Frame("mail", ()),)),
        Trace(GOOD.event, (Frame("first", ((1, None),)),)),
        Trace(GOOD.event, (Frame("retry", (("note", {}),)),)),
        Trace(replace(GOOD.event, retries=False), ()),
    ],
)
def test_invalid_trace(bad):
    with pytest.raises(ValueError):
        audit_disclosure(bad)
    with pytest.raises(ValueError):
        summarize_disclosures((GOOD, bad))


@pytest.mark.parametrize(
    "bad",
    [None, (), [], [GOOD], (GOOD, GOOD), (GOOD, normal("a", 0)), (GOOD, replace(GOOD, frames=()))],
)
def test_invalid_batch(bad):
    with pytest.raises(ValueError):
        summarize_disclosures(bad)


@pytest.fixture(scope="module")
def replay():
    return trial.replay()


@pytest.mark.parametrize("name", tuple(trial.CONTROLS))
def test_independent_control(replay, name):
    i = tuple(trial.CONTROLS).index(name)
    assert_audit(replay.controls[i], trial.CONTROLS[name])


def test_replay_totals(replay):
    small, large = replay.batches
    assert_summary(small.traces, Summary(7, 21, 0, 0, 0, "ok"))
    assert_summary(large.traces, Summary(70, 210, 0, 0, 0, "ok"))
    assert_summary(replay.controls, trial.CONTROL_SUMMARY)
    assert_summary(replay.controls[::-1], trial.CONTROL_SUMMARY)
