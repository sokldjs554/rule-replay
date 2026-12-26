"""Acceptance checks for the two public functions. All inputs are synthetic."""

from collections import Counter
from dataclasses import replace
from unittest.mock import Mock

import pytest
from handoff import audit_resolution, submit_handoff

from rule_replay.experiments.handoff_inputs import Notice, Resolution, Stored, ticket_for
from rule_replay.experiments.handoff_queue import temporary_queue
from rule_replay.experiments.handoff_trial import example, run
from rule_replay.experiments.preflight_inputs import Route
from rule_replay.experiments.reconcile_trial import Script
from rule_replay.experiments.reservation_inputs import MAX_VERSION, State
from rule_replay.experiments.triage_inputs import Proof

EVENT = example()
TICKET = ticket_for(EVENT)
REPORT = Notice(TICKET, "recorded")
KEY = EVENT.intent.key
GOOD = Proof(EVENT.intent.binding, "primary", State(8, KEY))
OTHER = "c" * 64
INVALID = [
    None,
    replace(EVENT, incident="bad"),
    replace(EVENT, retries=True),
    replace(EVENT, retries=2),
    replace(EVENT, reason="locked"),
    replace(EVENT, intent=replace(EVENT.intent, key="bad")),
]


@pytest.mark.parametrize("event", INVALID)
def test_submit_rejects_invalid_event_before_io(event):
    put = Mock()
    with pytest.raises(ValueError):
        submit_handoff(event, put)
    put.assert_not_called()


@pytest.mark.parametrize("reason", ["occupied", "changed", "missing", "unverified", "exhausted"])
def test_submit_first_and_identical_delivery(reason):
    event = replace(EVENT, reason=reason)
    ticket = ticket_for(event)
    with temporary_queue() as q:
        assert submit_handoff(event, q.put) == "created"
        assert submit_handoff(event, q.put) == "duplicate"
        assert q.tickets() == (ticket,) and q.puts == 2


@pytest.mark.parametrize(
    "patch", [{"incident": OTHER}, {"reason": "changed"}, {"retries": 0}, {"evidence": OTHER}]
)
@pytest.mark.parametrize("created", [False, True])
def test_submit_inconsistent_response_is_conflict(patch, created):
    put = Mock(return_value=Stored(created, replace(TICKET, **patch)))
    assert submit_handoff(EVENT, put) == "conflict"
    put.assert_called_once_with(TICKET)


@pytest.mark.parametrize(
    "patch",
    [
        {"intent": replace(EVENT.intent, revision=8)},
        {"reason": "missing"},
        {"intent": replace(EVENT.intent, key=OTHER)},
        {"retries": 0},
    ],
)
def test_submit_conflicting_retry_preserves_original(patch):
    with temporary_queue() as q:
        q.put(TICKET)
        assert submit_handoff(replace(EVENT, **patch), q.put) == "conflict"
        assert q.tickets() == (TICKET,) and q.puts == 2


def test_submit_same_order_different_execution():
    other = replace(EVENT, incident=OTHER)
    with temporary_queue() as q:
        assert submit_handoff(EVENT, q.put) == "created"
        assert submit_handoff(other, q.put) == "created"
        assert len(q.tickets()) == 2


@pytest.mark.parametrize("error", [TimeoutError, BlockingIOError])
def test_submit_never_retries_inside_call(error):
    put = Mock(side_effect=error)
    assert submit_handoff(EVENT, put) == "unknown"
    put.assert_called_once_with(TICKET)


@pytest.mark.parametrize(
    "bad",
    [
        None,
        {},
        True,
        Stored(1, TICKET),
        Stored(True, None),
        Stored(False, replace(TICKET, evidence="bad")),
    ],
)
def test_submit_malformed_response(bad):
    put = Mock(return_value=bad)
    with pytest.raises(ValueError):
        submit_handoff(EVENT, put)
    put.assert_called_once_with(TICKET)


def test_submit_bad_callback():
    with pytest.raises(ValueError):
        submit_handoff(EVENT, None)


@pytest.mark.parametrize("error", [RuntimeError, ValueError, ConnectionError])
def test_submit_other_errors(error):
    put = Mock(side_effect=error("unexpected"))
    with pytest.raises(error, match="unexpected"):
        submit_handoff(EVENT, put)
    put.assert_called_once_with(TICKET)


@pytest.mark.parametrize("event", INVALID)
def test_audit_invalid_event(event):
    read = Mock()
    with pytest.raises(ValueError):
        audit_resolution(event, None, read)
    read.assert_not_called()


@pytest.mark.parametrize("notice", [None, REPORT, Notice(TICKET, "hold")])
def test_audit_bad_callback(notice):
    with pytest.raises(ValueError):
        audit_resolution(EVENT, notice, None)


@pytest.mark.parametrize(
    "bad",
    [
        {},
        False,
        Notice(None, "hold"),
        Notice(TICKET, "approved"),
        Notice(replace(TICKET, reason="invalid"), "recorded"),
        Notice(replace(TICKET, evidence="bad"), "hold"),
    ],
)
def test_audit_invalid_notice(bad):
    read = Mock()
    with pytest.raises(ValueError):
        audit_resolution(EVENT, bad, read)
    read.assert_not_called()


@pytest.mark.parametrize(
    ("notice", "expected"),
    [
        (None, Resolution("pending", "waiting")),
        (Notice(TICKET, "hold"), Resolution("pending", "hold")),
        (
            Notice(replace(TICKET, incident=OTHER, evidence=OTHER), "recorded"),
            Resolution("disputed", "wrong_ticket"),
        ),
        (Notice(replace(TICKET, incident=OTHER), "hold"), Resolution("disputed", "wrong_ticket")),
        (Notice(replace(TICKET, retries=0), "recorded"), Resolution("disputed", "stale")),
        (Notice(replace(TICKET, reason="missing"), "recorded"), Resolution("disputed", "stale")),
        (Notice(replace(TICKET, evidence=OTHER), "recorded"), Resolution("disputed", "stale")),
    ],
)
def test_audit_no_read(notice, expected):
    read = Mock()
    assert audit_resolution(EVENT, notice, read) == expected
    read.assert_not_called()


@pytest.mark.parametrize(
    "event",
    [
        replace(EVENT, reason="unverified"),
        replace(EVENT, intent=replace(EVENT.intent, route=Route("승인", "unchanged"))),
        replace(EVENT, intent=replace(EVENT.intent, route=Route("검토", "verified"))),
    ],
)
def test_audit_recording_requires_verified_approval(event):
    read = Mock()
    ticket = ticket_for(event)
    assert audit_resolution(event, Notice(ticket, "recorded"), read) == Resolution(
        "disputed", "unverified"
    )
    assert audit_resolution(event, Notice(ticket, "hold"), read) == Resolution("pending", "hold")
    read.assert_not_called()


@pytest.mark.parametrize("version", [1, 7, 23, MAX_VERSION - 1])
@pytest.mark.parametrize("reason", ["exhausted", "changed", "occupied", "missing"])
def test_audit_exact_receipt(version, reason):
    event = replace(
        EVENT, reason=reason, intent=replace(EVENT.intent, revision=version, key=OTHER)
    )
    read = Mock(return_value=replace(GOOD, state=State(version + 1, OTHER)))
    assert audit_resolution(event, Notice(ticket_for(event), "recorded"), read) == Resolution(
        "resolved", "matched"
    )
    read.assert_called_once_with()


@pytest.mark.parametrize(
    ("patch", "reason"),
    [
        ({"source": "replica", "binding": OTHER, "state": None}, "not_primary"),
        ({"source": "replica"}, "not_primary"),
        ({"binding": OTHER, "state": None}, "wrong_order"),
        ({"state": None}, "missing"),
        ({"state": State(7, None)}, "empty"),
        ({"state": State(8, None)}, "changed"),
        ({"state": State(6, None)}, "changed"),
        ({"state": State(7, OTHER)}, "occupied"),
        ({"state": State(8, OTHER)}, "occupied"),
        ({"state": State(7, KEY)}, "changed"),
        ({"state": State(9, KEY)}, "changed"),
    ],
)
def test_audit_contradiction(patch, reason):
    read = Mock(return_value=replace(GOOD, **patch))
    assert audit_resolution(EVENT, REPORT, read) == Resolution("disputed", reason)
    read.assert_called_once_with()


@pytest.mark.parametrize(
    ("error", "reason"), [(TimeoutError, "timeout"), (BlockingIOError, "locked")]
)
def test_audit_unknown_is_not_contradiction(error, reason):
    read = Mock(side_effect=error)
    assert audit_resolution(EVENT, REPORT, read) == Resolution("pending", reason)
    read.assert_called_once_with()


@pytest.mark.parametrize(
    "bad",
    [
        None,
        {},
        replace(GOOD, source="cache"),
        replace(GOOD, binding="bad"),
        replace(GOOD, source="replica", state=State(8, "bad")),
    ],
)
def test_audit_malformed_read(bad):
    read = Mock(return_value=bad)
    with pytest.raises(ValueError):
        audit_resolution(EVENT, REPORT, read)
    read.assert_called_once_with()


@pytest.mark.parametrize("error", [RuntimeError, ValueError, ConnectionError])
def test_audit_other_errors(error):
    read = Mock(side_effect=error("unexpected"))
    with pytest.raises(error, match="unexpected"):
        audit_resolution(EVENT, REPORT, read)
    read.assert_called_once_with()


@pytest.mark.parametrize(("model", "n"), [("0.5B", 1), ("1.5B", 10)])
def test_replay(model, n):
    replay = run(model, Script(), submit_handoff, audit_resolution)
    assert not any(r.errors for r in replay.rows)
    assert Counter(replay.deliveries) == {"created": 7 * n, "duplicate": 7 * n, "conflict": 7 * n}
    base = [r for r in replay.rows if r.condition == "base"]
    controls = [r for r in replay.rows if r.condition != "base"]
    assert len(base) == replay.tickets == 7 * n
    assert all(r.result == Resolution("pending", "waiting") for r in base)
    assert Counter(r.result.status for r in controls) == {
        "pending": 3 * n,
        "disputed": 13 * n,
        "resolved": n,
    }
    assert not any(r.result.status == "resolved" and not r.saved for r in controls)
