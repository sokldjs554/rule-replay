"""Public contracts for the two learner functions, all based on synthetic sources."""

from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from corroboration import propose, rebuild_window
from corroboration_demo import FRESH, FRESH_TRACE, SOURCE, TRACE

from rule_replay.experiments.corroboration_inputs import Proposal
from rule_replay.experiments.policy_focus import WindowFacts
from rule_replay.models import KST


@pytest.mark.parametrize(
    "source,want",
    [
        (SOURCE, TRACE.facts),
        (FRESH, FRESH_TRACE.facts),
        (replace(SOURCE, anchor="receipt"), WindowFacts(1, 7, "days", True, "confirmed")),
        (
            replace(FRESH, anchor="purchase"),
            WindowFacts(87000, 86400, "seconds", True, "confirmed"),
        ),
        (replace(SOURCE, limit=2, inclusive=False), WindowFacts(2, 2, "days", False, "confirmed")),
        (replace(SOURCE, requested=SOURCE.receipt), WindowFacts(1, 7, "days", True, "confirmed")),
        (
            replace(FRESH, requested=FRESH.receipt),
            WindowFacts(0, 86400, "seconds", True, "confirmed"),
        ),
        (
            replace(FRESH, requested=FRESH.requested + timedelta(seconds=1)),
            WindowFacts(86401, 86400, "seconds", True, "confirmed"),
        ),
        (replace(FRESH, requested=FRESH.requested + timedelta(microseconds=1)), None),
        (
            replace(
                FRESH,
                receipt=FRESH.receipt.replace(microsecond=12),
                requested=FRESH.requested.replace(microsecond=12),
            ),
            FRESH_TRACE.facts,
        ),
    ],
)
def test_rebuild_window(source, want):
    assert rebuild_window(source) == want


@pytest.mark.parametrize(
    "transition,purchase_day,request_day,expected",
    [
        ("unspecified", 3, 4, None),
        ("existing_orders", 3, 4, None),
        ("new_orders_only", 3, 4, None),
        ("unspecified", 3, 5, "uncertain"),
        ("unspecified", 3, 6, "uncertain"),
        ("existing_orders", 3, 5, "confirmed"),
        ("new_orders_only", 3, 5, None),
        ("unspecified", 5, 5, "confirmed"),
        ("new_orders_only", 5, 6, "confirmed"),
        ("existing_orders", 6, 7, "confirmed"),
    ],
)
def test_rebuild_applicability(transition, purchase_day, request_day, expected):
    def at(day):
        return datetime(2027, 1, day, 0, 10, tzinfo=KST).astimezone(UTC)

    source = replace(
        SOURCE,
        purchase=at(purchase_day),
        receipt=at(purchase_day),
        requested=at(request_day),
        effective_from=date(2027, 1, 5),
        transition=transition,
    )
    result = rebuild_window(source)
    if expected is None:
        assert result is None
    else:
        assert result == WindowFacts(request_day - purchase_day, 7, "days", True, expected)


@pytest.mark.parametrize("month,day,elapsed", [(3, 14, 82800), (11, 7, 90000)])
def test_rebuild_elapsed_uses_real_instants(month, day, elapsed):
    zone = ZoneInfo("America/New_York")
    start = datetime(2027, month, day, 0, tzinfo=zone)
    source = replace(FRESH, purchase=start, receipt=start, requested=start + timedelta(days=1))
    assert rebuild_window(source) == WindowFacts(elapsed, 86400, "seconds", True, "confirmed")


@pytest.mark.parametrize(
    "source",
    [
        None,
        replace(SOURCE, limit=0),
        replace(SOURCE, unit="days"),
        replace(SOURCE, requested=SOURCE.purchase),
    ],
)
def test_rebuild_invalid(source):
    with pytest.raises(ValueError):
        rebuild_window(source)


@pytest.mark.parametrize(
    "trace,source",
    [
        (TRACE, SOURCE),
        (FRESH_TRACE, FRESH),
        (
            replace(TRACE, facts=replace(TRACE.facts, inclusive=False)),
            replace(SOURCE, inclusive=False),
        ),
    ],
)
def test_propose_supported(trace, source):
    assert propose(trace, source) == Proposal("승인", "corroborated")


@pytest.mark.parametrize(
    "source,reason",
    [
        (None, "missing_source"),
        (replace(SOURCE, binding="b" * 64), "wrong_source"),
        (replace(SOURCE, effective_from=date(2027, 1, 4)), "unconfirmed"),
        (replace(SOURCE, effective_from=date(2027, 1, 7)), "unconfirmed"),
        (
            replace(SOURCE, effective_from=date(2027, 1, 4), transition="new_orders_only"),
            "unconfirmed",
        ),
        (replace(SOURCE, limit=8), "conflict"),
        (replace(SOURCE, limit=1), "conflict"),
        (replace(SOURCE, inclusive=False), "conflict"),
        (replace(SOURCE, unit="elapsed_hour"), "conflict"),
        (replace(SOURCE, anchor="receipt"), "conflict"),
        (
            replace(SOURCE, binding="c" * 64, limit=3, effective_from=date(2028, 1, 1)),
            "wrong_source",
        ),
    ],
)
def test_propose_evidence(source, reason):
    assert propose(TRACE, source) == Proposal("검토", reason)


@pytest.mark.parametrize(
    "trace",
    [
        replace(TRACE, reply="검토"),
        replace(TRACE, reply=None),
        replace(TRACE, reply="승인", shadow="승인"),
        replace(TRACE, original=None, called=False, reply=None, shadow=None),
        replace(TRACE, original="승인", called=False, reply=None, shadow="승인"),
        replace(TRACE, original="검토", called=False, reply=None, shadow="검토"),
        replace(
            TRACE, called=False, reply=None, facts=replace(TRACE.facts, applicability="uncertain")
        ),
        replace(
            TRACE, called=False, reply=None, shadow="거절", facts=replace(TRACE.facts, elapsed=8)
        ),
    ],
)
@pytest.mark.parametrize("source", [None, SOURCE, replace(SOURCE, binding="c" * 64)])
def test_propose_preserves_unrelated(trace, source):
    assert propose(trace, source) == Proposal(trace.shadow, "unchanged")


@pytest.mark.parametrize(
    "trace,source",
    [
        (None, None),
        (replace(TRACE, reply="승인"), SOURCE),
        (replace(TRACE, shadow="승인"), None),
        (TRACE, replace(SOURCE, limit=True)),
        (replace(TRACE, reply=None), replace(SOURCE, inclusive=0)),
    ],
)
def test_propose_invalid(trace, source):
    with pytest.raises(ValueError):
        propose(trace, source)


def test_propose_never_rounds_fractional_excess_down():
    over = replace(FRESH, requested=FRESH.requested + timedelta(microseconds=1))
    assert propose(FRESH_TRACE, over) == Proposal("검토", "unconfirmed")


def test_propose_boundary_is_part_of_the_evidence():
    exclusive = replace(FRESH, inclusive=False)
    assert propose(FRESH_TRACE, exclusive) == Proposal("검토", "conflict")
