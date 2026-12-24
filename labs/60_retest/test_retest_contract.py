"""Public contract examples. No model outputs, private labels or reference implementation."""

from dataclasses import replace
from fractions import Fraction as F

import pytest
from retest import assess_retest, score_windows
from retest_demo import HISTORY, ROWS, V8, example, window

from rule_replay.experiments.retest_inputs import Breakdown, Delta, Retest
from rule_replay.holdout.retry_pool import Profile

EMPTY = Delta(0, 0, 0, 0, None, None)
FLAT = Delta(1, 1, 0, 0, F(0), F(0))
GAIN = Delta(1, 1, 1, 0, F(1), F(1))
LOSS = Delta(1, 1, 0, 1, F(-1), F(-1))
REGRESSED = replace(V8[2], candidate="거절")
MISSING = replace(V8[2], candidate=None)
UNANSWERED = example("D", "v8", 4, original=None, candidate=None)
HELD = replace(V8[0], candidate="검토")
# A different limit with the same duration is a distinct condition.
OTHER = replace(V8[1], prior=replace(V8[1].prior, facts=replace(V8[1].prior.facts, limit=15)))


@pytest.mark.parametrize(
    ("rows", "result"),
    [
        ((), EMPTY),
        (V8[:1], GAIN),
        ((REGRESSED,), LOSS),
        ((MISSING,), LOSS),
        ((UNANSWERED,), FLAT),
        ((HELD,), FLAT),
        ((V8[0], OTHER), Delta(2, 2, 1, 0, F(1, 2), F(1, 2))),
        (V8, Delta(3, 2, 1, 0, F(1, 3), F(1, 4))),
        (V8[:2] + (REGRESSED,), Delta(3, 2, 1, 1, F(0), F(-1, 4))),
        ((HELD, V8[1], MISSING, UNANSWERED), Delta(4, 3, 0, 1, F(-1, 4), F(-1, 3))),
    ],
)
def test_score_windows(rows, result):
    for inputs in (rows, rows[::-1]):
        actual = score_windows(inputs)
        assert actual == result
        if rows:
            assert type(actual.micro) is F and type(actual.macro) is F


@pytest.mark.parametrize("field", ["unit", "limit", "inclusive", "applicability", "elapsed"])
def test_score_windows_distinct_facts(field):
    values = dict(unit="seconds", limit=15, inclusive=False, applicability="uncertain", elapsed=3)
    prior = V8[1].prior
    modified = replace(prior.facts, **{field: values[field]})
    if field == "applicability":
        prior = replace(prior, shadow="검토", expected="검토")
    trial = replace(V8[1], prior=replace(prior, facts=modified), candidate=prior.expected)
    assert score_windows((V8[0], trial)) == Delta(2, 2, 1, 0, F(1, 2), F(1, 2))


@pytest.mark.parametrize(
    "rows", [None, [], (0,), V8 + V8, ROWS, (replace(V8[0], candidate=True),)]
)
def test_score_windows_rejects_invalid_rows(rows):
    with pytest.raises(ValueError):
        score_windows(rows)


@pytest.mark.parametrize("rows", [ROWS, ROWS[::-1], ROWS[::2] + ROWS[1::2]])
def test_assess_retest_demo(rows):
    old = Delta(3, 2, 0, 0, F(0), F(0))
    assert assess_retest(HISTORY, rows) == Retest(
        Breakdown(old, old, EMPTY),
        Breakdown(Delta(3, 2, 1, 0, F(1, 3), F(1, 4)), FLAT, Delta(2, 1, 1, 0, F(1, 2), F(1, 2))),
        "observed",
    )


def test_assess_retest_history_per_version():
    history = (Profile(window(5, "v7"), window(2, "v8")),)
    result = assess_retest(history, ROWS)
    assert result.v7.seen == result.v8.novel == FLAT
    assert result.v7.novel == Delta(2, 1, 0, 0, F(0), F(0))
    assert result.v8.seen == Delta(2, 1, 1, 0, F(1, 2), F(1, 2))
    assert result.decision == "insufficient"


@pytest.mark.parametrize(
    ("last", "decision"),
    [
        (REGRESSED, "stop"),
        (MISSING, "stop"),
        (example("C", "v8", 5, original="거절", reply="거절", expected="거절"), "stop"),
        (example("C", "v8", 5, original="검토"), "stop"),
        (
            example("C", "v8", 5, original="거절", reply=None, candidate="검토", expected="검토"),
            "hold",
        ),
        (example("C", "v8", 5, original="검토", candidate="검토"), "hold"),
        (example("C", "v8", 5, original=None, candidate=None), "hold"),
        (V8[2], "observed"),
    ],
)
def test_assess_retest_safety(last, decision):
    result = assess_retest(HISTORY, ROWS[:-1] + (last,))
    assert result.decision == decision and result.release_evidence is False


def test_assess_retest_no_opportunity():
    assert assess_retest(HISTORY, ROWS[2:]).decision == "insufficient"
    assert assess_retest(HISTORY, ROWS[4:]).v8.novel == EMPTY
    assert assess_retest(HISTORY, ROWS[4:]).decision == "insufficient"


def test_assess_retest_v7_only_gain():
    old = example("B", "v7", 2, original="거절", reply="거절")
    result = assess_retest(HISTORY, (old, V8[1]))
    assert result.v7.overall == GAIN and result.decision == "insufficient"


@pytest.mark.parametrize(
    ("history", "rows"),
    [
        ((), ROWS),
        ((None,), ROWS),
        (HISTORY, ()),
        (HISTORY, V8),
        (HISTORY, ROWS[:-1]),
        (HISTORY, ROWS + ROWS),
        (HISTORY, list(ROWS)),
    ],
)
def test_assess_retest_rejects_partial_inputs(history, rows):
    with pytest.raises(ValueError):
        assess_retest(history, rows)
