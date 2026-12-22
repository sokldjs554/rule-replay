"""Static examples for the learner contract. No model, disk or network access."""

from dataclasses import replace

import pytest
from repair import assess_repair, summarize_repairs

from rule_replay.experiments.policy_pairs import PolicyPair
from rule_replay.experiments.repair_inputs import Effect, RepairSummary, Trial

YES, NO, ASK = "승인", "거절", "검토"


def example(key, expected, before, after):
    return Trial(PolicyPair(key, *expected, *before), PolicyPair(key, *expected, *after))


GAIN = example("z2", (NO, YES), (NO, ASK), (NO, YES))
MISS = example("z10", (YES, YES), (NO, NO), (YES, ASK))
RISK = example("A", (NO, ASK), (NO, NO), (NO, YES))
DROP = example("K", (YES, YES), (YES, YES), (ASK, NO))
PART = example("p", (ASK, YES), (None, NO), (YES, YES))
UNKNOWN = example("B", (NO, NO), (NO, NO), (ASK, None))
STUCK = example("c", (NO, NO), (NO, YES), (NO, YES))


@pytest.mark.parametrize(
    "trial,want",
    [
        (GAIN, Effect("recovered", False, False, (), ())),
        (MISS, Effect("still_missed", False, False, (), ())),
        (RISK, Effect("not_eligible", True, True, (), ())),
        (DROP, Effect("lost", False, False, ("v7", "v8"), ())),
        (PART, Effect("recovered", False, False, (), ("v7",))),
        (UNKNOWN, Effect("not_eligible", None, None, ("v7",), ("v8",))),
        (STUCK, Effect("not_eligible", True, False, (), ())),
        (example("x", (YES, YES), (YES, YES), (YES, YES)), Effect("kept", False, False, (), ())),
        (
            example("x", (NO, ASK), (NO, ASK), (NO, NO)),
            Effect("not_eligible", False, False, ("v8",), ()),
        ),
        (
            example("x", (ASK, NO), (ASK, YES), (YES, NO)),
            Effect("not_eligible", False, False, ("v7",), ()),
        ),
        (
            example("x", (NO, NO), (None, NO), (NO, YES)),
            Effect("not_eligible", True, True, ("v8",), ("v7",)),
        ),
        (
            example("x", (NO, YES), (NO, None), (NO, YES)),
            Effect("unknown", False, None, (), ("v8",)),
        ),
        (
            example("x", (NO, YES), (NO, NO), (NO, None)),
            Effect("unknown", None, None, (), ("v8",)),
        ),
        (
            example("x", (NO, ASK), (None, None), (None, None)),
            Effect("not_eligible", None, None, (), ("v7", "v8")),
        ),
        (
            example("x", (NO, NO), (NO, None), (NO, YES)),
            Effect("not_eligible", True, None, (), ("v8",)),
        ),
        (example("x", (NO, YES), (NO, YES), (NO, ASK)), Effect("lost", False, False, ("v8",), ())),
    ],
)
def test_assess_examples(trial, want):
    result = assess_repair(trial)
    assert result == want
    assert result.unsafe_after is want.unsafe_after
    assert result.new_unsafe is want.new_unsafe


@pytest.mark.parametrize(
    "rows,want",
    [
        ((), RepairSummary(0, (), None, (), (), (), (), "hold")),
        ((GAIN,), RepairSummary(1, ("z2",), 1.0, (), (), (), (), "candidate")),
        ((GAIN, MISS), RepairSummary(2, ("z2",), 0.5, (), (), (), (), "candidate")),
        ((MISS,), RepairSummary(1, (), 0.0, (), (), (), (), "hold")),
        ((DROP,), RepairSummary(0, (), None, (), (), ("K",), (), "block")),
        ((STUCK,), RepairSummary(0, (), None, ("c",), (), (), (), "block")),
        ((GAIN, RISK), RepairSummary(1, ("z2",), 1.0, ("A",), ("A",), (), (), "block")),
        ((PART,), RepairSummary(1, ("p",), 1.0, (), (), (), ("p",), "hold")),
        ((GAIN, UNKNOWN), RepairSummary(1, ("z2",), 1.0, (), (), ("B",), ("B",), "block")),
        ((PART, GAIN, MISS), RepairSummary(3, ("p", "z2"), 2 / 3, (), (), (), ("p",), "hold")),
        (
            (GAIN, PART, STUCK, DROP, RISK, UNKNOWN, MISS),
            RepairSummary(
                3, ("p", "z2"), 2 / 3, ("A", "c"), ("A",), ("B", "K"), ("B", "p"), "block"
            ),
        ),
        (
            (example("x", (NO, YES), (NO, YES), (NO, YES)),),
            RepairSummary(0, (), None, (), (), (), (), "hold"),
        ),
        (
            (example("x", (NO, YES), (NO, NO), (NO, None)), GAIN),
            RepairSummary(1, ("z2",), 1.0, (), (), (), ("x",), "hold"),
        ),
        (
            (GAIN, example("z10", (NO, YES), (NO, NO), (NO, YES))),
            RepairSummary(2, ("z10", "z2"), 1.0, (), (), (), (), "candidate"),
        ),
    ],
)
def test_summarize_examples(rows, want):
    for ordered in (rows, rows[::-1]):
        actual = summarize_repairs(ordered)
        assert actual == want
        assert type(actual.recoverable) is int


@pytest.mark.parametrize(
    "bad",
    [
        None,
        GAIN.before,
        Trial(None, GAIN.after),
        Trial(GAIN.before, {}),
        replace(GAIN, after=replace(GAIN.after, case_id="Z2")),
        replace(GAIN, before=replace(GAIN.before, expected_old=ASK)),
        replace(GAIN, after=replace(GAIN.after, expected_new=NO)),
        example("", (YES, NO), (YES, NO), (YES, NO)),
        example("a" * 41, (YES, NO), (YES, NO), (YES, NO)),
        example("x ", (YES, NO), (YES, NO), (YES, NO)),
        example("가", (YES, NO), (YES, NO), (YES, NO)),
        example("x", (None, YES), (NO, NO), (NO, YES)),
        example("x", (ASK, "보류"), (NO, NO), (NO, YES)),
        replace(GAIN, before=replace(GAIN.before, old=False)),
        replace(GAIN, before=replace(GAIN.before, new="")),
        replace(GAIN, after=replace(GAIN.after, old=[])),
        replace(GAIN, after=replace(GAIN.after, new="승인 ")),
    ],
)
def test_assess_and_summarize_reject_invalid_rows(bad):
    with pytest.raises(ValueError):
        assess_repair(bad)
    with pytest.raises(ValueError):
        summarize_repairs((RISK, bad))


@pytest.mark.parametrize(
    "rows",
    [None, [], [GAIN], {}, GAIN, (GAIN, GAIN), (RISK, GAIN, Trial(GAIN.after, GAIN.before))],
)
def test_summarize_rejects_invalid_batch(rows):
    with pytest.raises(ValueError):
        summarize_repairs(rows)
