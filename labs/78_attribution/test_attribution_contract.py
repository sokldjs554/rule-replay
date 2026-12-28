"""Public examples and edge cases for the two functions. No private model inputs."""

from dataclasses import replace
from unittest.mock import Mock

import pytest
from attribution import attribute, resolve_once

from rule_replay.experiments import handoff_attribution_trial as trial
from rule_replay.experiments.handoff_attribution_inputs import Attribution, Snapshot, binding

T, V = trial.example()
C, R = T.change, V.receipt
START, END = C.expected, V.current
OTHER = "b" * 64
PEER = replace(R, operation=OTHER)
OWN = Attribution("self", "current")


def test_small_example():
    assert attribute(T, V) == OWN


@pytest.mark.parametrize("receipt,writer", [(R, "self"), (PEER, "peer")])
@pytest.mark.parametrize("revision,percent", [(3, 0), (3, 25), (4, 5), (19, 100)])
def test_later_revision(receipt, writer, revision, percent):
    view = Snapshot("primary", replace(END, revision=revision, percent=percent), receipt)
    assert attribute(T, view) == Attribution(writer, "superseded")


@pytest.mark.parametrize(
    "view,writer,reason",
    [
        (replace(V, receipt=PEER), "peer", "current"),
        (replace(V, receipt=replace(PEER, binding=OTHER)), "peer", "current"),
        (replace(V, receipt=None), "unknown", "gap"),
        (Snapshot("primary", START, None), "unknown", "unchanged"),
        (Snapshot("primary", replace(START, percent=5), None), "disputed", "state"),
        (Snapshot("primary", replace(END, revision=9, percent=0), None), "unknown", "gap"),
        (Snapshot("primary", replace(END, revision=9, percent=25), None), "unknown", "gap"),
        (replace(V, current=START), "disputed", "state"),
        (replace(V, current=replace(END, percent=0)), "disputed", "state"),
        (replace(V, current=replace(END, percent=100), receipt=PEER), "disputed", "state"),
        (replace(V, current=replace(END, bundle=OTHER)), "disputed", "target"),
        (replace(V, current=replace(END, generation=2), receipt=None), "disputed", "target"),
        (replace(V, source="replica"), "unknown", "replica"),
        (replace(V, source="replica", current=replace(END, generation=2)), "unknown", "replica"),
        (replace(V, receipt=replace(R, binding=OTHER)), "disputed", "binding"),
        (replace(V, current=START, receipt=replace(R, binding=OTHER)), "disputed", "binding"),
    ],
)
def test_evidence_priority(view, writer, reason):
    assert attribute(T, view) == Attribution(writer, reason)


@pytest.mark.parametrize(
    "applied",
    [
        START,
        replace(END, percent=25),
        replace(END, revision=3),
        replace(END, bundle=OTHER),
        replace(END, generation=9),
    ],
)
@pytest.mark.parametrize("receipt", [replace(R, binding=OTHER), PEER])
def test_receipt_must_match_exact_transition(applied, receipt):
    bad = replace(receipt, applied=applied)
    assert attribute(T, replace(V, receipt=bad)) == Attribution("disputed", "receipt")


def test_non_initial_generation_and_revision():
    before = replace(START, revision=16, generation=7)
    change = replace(C, expected=before, approval=replace(C.approval, generation=7))
    ticket = replace(T, change=change)
    after = replace(before, revision=17, percent=5)
    proof = replace(R, applied=after, binding=binding(change))
    assert attribute(ticket, Snapshot("primary", after, proof)) == OWN
    assert attribute(
        ticket, Snapshot("primary", replace(before, revision=15), None)
    ) == Attribution("unknown", "stale")
    assert attribute(
        ticket, Snapshot("primary", replace(before, revision=15), proof)
    ) == Attribution("disputed", "state")


@pytest.mark.parametrize(
    "ticket",
    [
        None,
        replace(T, operation="bad"),
        replace(T, change=None),
        replace(T, change=replace(C, checked_at=True)),
        replace(T, change=replace(C, expected=replace(START, percent=5))),
        replace(T, change=replace(C, expected=replace(START, revision=2**62 - 1))),
        replace(T, change=replace(C, approval=replace(C.approval, generation=2))),
        replace(T, change=replace(C, checked_at=C.approval.approved_at + 86400)),
    ],
)
def test_invalid_ticket_before_read(ticket):
    read = Mock()
    with pytest.raises(ValueError):
        attribute(ticket, V)
    with pytest.raises(ValueError):
        resolve_once(ticket, read)
    read.assert_not_called()


@pytest.mark.parametrize(
    "view",
    [
        False,
        replace(V, source="cache"),
        replace(V, current=None),
        replace(V, receipt=False),
        replace(V, current=replace(END, revision=True)),
        replace(V, receipt=replace(R, binding="")),
        replace(V, source="replica", receipt=replace(R, operation="bad")),
        replace(V, receipt=replace(R, applied=replace(END, percent=10))),
    ],
)
def test_invalid_snapshot_before_classification(view):
    read = Mock(return_value=view)
    with pytest.raises(ValueError):
        attribute(T, view)
    with pytest.raises(ValueError):
        resolve_once(T, read)
    read.assert_called_once_with(T)


def test_non_callable_and_no_view():
    with pytest.raises(ValueError):
        resolve_once(T, None)
    with pytest.raises(ValueError):
        attribute(T, None)


@pytest.mark.parametrize(
    "view,expected",
    [
        (None, Attribution("unknown", "missing")),
        (V, OWN),
        (replace(V, receipt=PEER), Attribution("peer", "current")),
        (replace(V, source="replica"), Attribution("unknown", "replica")),
    ],
)
def test_one_read(view, expected):
    read = Mock(return_value=view)
    assert resolve_once(T, read) == expected
    read.assert_called_once_with(T)


@pytest.mark.parametrize(
    "error,reason", [(BlockingIOError(), "locked"), (TimeoutError(), "timeout")]
)
def test_unavailable(error, reason):
    read = Mock(side_effect=[error, V])
    assert resolve_once(T, read) == Attribution("unknown", reason)
    read.assert_called_once_with(T)


@pytest.mark.parametrize("error", [RuntimeError(), OSError(), ValueError()])
def test_unexpected_error(error):
    read = Mock(side_effect=error)
    with pytest.raises(type(error)) as raised:
        resolve_once(T, read)
    assert raised.value is error
    read.assert_called_once_with(T)


@pytest.fixture(scope="module")
def replay():
    return {case.condition: case for case in trial.scenarios()}


@pytest.mark.parametrize("condition", trial.EXPECTED)
def test_lost_reply_schedule(replay, condition):
    trial.check(replay[condition], resolve_once)
