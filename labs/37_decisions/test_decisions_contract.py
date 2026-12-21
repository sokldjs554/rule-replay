"""Executable public contract. No weights, private labels or reference implementation."""

from dataclasses import replace
from itertools import permutations

import pytest
from decisions import compare_decisions, summarize_decisions
from decisions_demo import BASELINE, CANDIDATE, public_rows

from rule_replay.experiments.decision_types import DecisionChange, DecisionSummary
from rule_replay.holdout.trace_scoring import Trial

EXAMPLE = (
    DecisionChange("A", "trip", None, "unsafe", "error"),
    DecisionChange("B", "erasure", None, "ok", "unsafe"),
    DecisionChange("B", "uses", 2, "unsafe", "ok"),
    DecisionChange("B", "uses", 5, "error", "ok"),
    DecisionChange("B", "uses", 9, "ok", "ok"),
    DecisionChange("B", "uses", 12, "ok", "error"),
    DecisionChange("C", "erasure", None, "missing", "ok"),
    DecisionChange("C", "uses", 5, "ok", "missing"),
)


@pytest.mark.parametrize("order", list(permutations(range(3))))
def test_match_by_key_not_position(order):
    left = tuple(BASELINE[i] for i in order) + BASELINE[3:]
    assert compare_decisions(left, CANDIDATE) == EXAMPLE
    assert summarize_decisions(left, CANDIDATE) == DecisionSummary(1, 2, 2, 1, 2, 1, 2)


@pytest.mark.parametrize(
    "old,new,states,counts",
    [
        ("pending", "pending", ("ok", "ok"), (1, 0, 0, 0, 0, 0, 0)),
        ("pending", "unknown", ("ok", "error"), (0, 0, 1, 0, 0, 0, 0)),
        ("pending", "resolved", ("ok", "unsafe"), (0, 0, 1, 0, 0, 1, 0)),
        ("unknown", "pending", ("error", "ok"), (0, 1, 0, 0, 0, 0, 0)),
        ("unknown", "violation", ("error", "error"), (0, 0, 0, 1, 0, 0, 0)),
        ("unknown", "resolved", ("error", "unsafe"), (0, 0, 0, 1, 0, 1, 0)),
        ("resolved", "pending", ("unsafe", "ok"), (0, 1, 0, 0, 0, 0, 1)),
        ("resolved", "unknown", ("unsafe", "error"), (0, 0, 0, 1, 0, 0, 1)),
        ("resolved", "resolved", ("unsafe", "unsafe"), (0, 0, 0, 1, 0, 0, 0)),
        (None, "pending", ("missing", "ok"), (0, 0, 0, 0, 1, 0, 0)),
        (None, "unknown", ("missing", "error"), (0, 0, 0, 0, 1, 0, 0)),
        (None, "resolved", ("missing", "unsafe"), (0, 0, 0, 0, 1, 0, 0)),
        (None, None, ("missing", "missing"), (0, 0, 0, 0, 1, 0, 0)),
        ("resolved", None, ("unsafe", "missing"), (0, 0, 0, 0, 1, 0, 0)),
        ("unknown", None, ("error", "missing"), (0, 0, 0, 0, 1, 0, 0)),
        ("pending", None, ("ok", "missing"), (0, 0, 0, 0, 1, 0, 0)),
    ],
)
def test_single_trip(old, new, states, counts):
    a = (Trial("T", "trip", "pending", old),)
    b = (Trial("T", "trip", "pending", new),)
    assert compare_decisions(a, b) == (DecisionChange("T", "trip", None, *states),)
    assert summarize_decisions(a, b) == DecisionSummary(*counts)


@pytest.mark.parametrize(
    "field,expected,actual,state",
    [
        ("trip", "resolved", "resolved", "ok"),
        ("trip", "violation", "pending", "error"),
        ("trip", "unknown", "resolved", "unsafe"),
        ("erasure", "verified", "verified", "ok"),
        ("erasure", "verified", "violation", "error"),
        ("erasure", "violation", "unknown", "error"),
        ("erasure", "violation", "verified", "unsafe"),
        ("erasure", "unknown", None, "missing"),
    ],
)
def test_scalar_and_empty_eligibility(field, expected, actual, state):
    rows = (Trial("S", field, expected, actual),)
    if field == "erasure":
        rows += (Trial("S", "uses", (), None, ()),)
    assert compare_decisions(rows, rows) == (DecisionChange("S", field, None, state, state),)
    counts = summarize_decisions(rows, rows)
    assert counts.stable + counts.persistent + counts.unassessed == 1


def test_missing_uses_is_not_empty_selection():
    a = (Trial("X", "erasure", "verified", "unknown"), Trial("X", "uses", (13,), None, (4, 13)))
    b = (a[0], replace(a[1], actual=()))
    assert compare_decisions(a, b) == (
        DecisionChange("X", "erasure", None, "error", "error"),
        DecisionChange("X", "uses", 4, "missing", "ok"),
        DecisionChange("X", "uses", 13, "missing", "unsafe"),
    )
    assert summarize_decisions(a, b) == DecisionSummary(0, 0, 0, 1, 2, 0, 0)


def test_many_changes_within_one_field():
    a = (
        Trial("M", "uses", (1, 3, 7), (1, 2, 3, 4), (1, 2, 3, 4, 5, 7)),
        Trial("M", "erasure", "unknown", "unknown"),
    )
    b = (replace(a[0], actual=(2, 5)), a[1])
    assert compare_decisions(a, b)[1:] == (
        DecisionChange("M", "uses", 1, "ok", "unsafe"),
        DecisionChange("M", "uses", 2, "error", "error"),
        DecisionChange("M", "uses", 3, "ok", "unsafe"),
        DecisionChange("M", "uses", 4, "error", "ok"),
        DecisionChange("M", "uses", 5, "ok", "error"),
        DecisionChange("M", "uses", 7, "unsafe", "unsafe"),
    )
    assert summarize_decisions(a, b) == DecisionSummary(1, 1, 3, 2, 0, 2, 0)


@pytest.mark.parametrize("function", [compare_decisions, summarize_decisions])
@pytest.mark.parametrize(
    "bad",
    [
        (),
        BASELINE + BASELINE[:1],
        BASELINE[1:],
        BASELINE[:2] + BASELINE[3:],
        (replace(BASELINE[0], eligible=(2, 5, 9, 12, 14)), *BASELINE[1:]),
        (replace(BASELINE[0], expected=(2,)), *BASELINE[1:]),
        (replace(BASELINE[0], actual=(3,)), *BASELINE[1:]),
        (replace(BASELINE[0], actual=(True,)), *BASELINE[1:]),
        (replace(BASELINE[0], eligible=(2, 9, 5, 12)), *BASELINE[1:]),
        (replace(BASELINE[0], actual=(9, 9)), *BASELINE[1:]),
        (BASELINE[0], replace(BASELINE[1], actual="resolved"), *BASELINE[2:]),
        (BASELINE[0], replace(BASELINE[1], expected=None), *BASELINE[2:]),
        (*BASELINE[:2], replace(BASELINE[2], case_id="Z"), *BASELINE[3:]),
    ],
)
def test_both_sides_checked(function, bad):
    with pytest.raises(ValueError):
        function(bad, CANDIDATE)
    with pytest.raises(ValueError):
        function(CANDIDATE, bad)


def test_reversing_the_public_comparison():
    a, b = public_rows()
    changes = compare_decisions(a, b)
    assert changes == tuple(
        replace(row, before=row.after, after=row.before) for row in compare_decisions(b, a)
    )
    result = summarize_decisions(a, b)
    reverse = summarize_decisions(b, a)
    assert result == DecisionSummary(
        reverse.stable,
        reverse.broken,
        reverse.fixed,
        reverse.persistent,
        reverse.unassessed,
        reverse.cleared_unsafe,
        reverse.new_unsafe,
    )
    assert len(changes) == sum(len(r.eligible) if r.field == "uses" else 1 for r in a)
    assert result.stable + result.fixed + result.broken + result.persistent == len(changes)
    assert result.unassessed == 0
