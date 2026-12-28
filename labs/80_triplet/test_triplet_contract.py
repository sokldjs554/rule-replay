"""Run explicitly while the exercise is open. All cases are synthetic."""

from dataclasses import replace

import pytest
from triplet import judge

from rule_replay.audit.causes import TRIPLES
from rule_replay.audit.diagnosis import PLAN, Diagnosis, Probe

ALL = PLAN + TRIPLES
A, B = TRIPLES[4], TRIPLES[-1]


def series(*passed, unknown=()):
    return tuple(
        Probe(f, "unknown" if f in unknown else "pass" if f in passed else "fail") for f in ALL
    )


def test_distinct_triplet():
    assert judge(series(B)) == Diagnosis("joint", (B,))


def test_alternatives_are_canonical():
    scrambled = tuple(Probe(p.fixed[::-1], p.result) for p in reversed(series(B, A)))
    assert judge(scrambled) == Diagnosis("ambiguous", (A, B))


@pytest.mark.parametrize("rows", [series(), series(A, unknown=(B,)), series(A, unknown=((),))])
def test_abstain(rows):
    assert judge(rows) == Diagnosis("unknown")


@pytest.mark.parametrize("passed", [(), PLAN[3], PLAN[-1]])
def test_smaller_success_is_ineligible_even_with_a_gap(passed):
    with pytest.raises(ValueError):
        judge(series(passed, A, unknown=(B,)))


@pytest.mark.parametrize(
    "rows",
    [
        series()[:-1],
        series() + (Probe(A[::-1], "pass"),),
        series()[:-1] + (Probe(A[::-1], "pass"),),
        series()[:-1] + (Probe(("tool", "tool", "grader"), "fail"),),
        series()[:-1] + (Probe(("other",), "fail"),),
        series()[:-1] + (Probe(("tool", "model", "policy", "grader"), "fail"),),
        series()[:-1] + (replace(series()[-1], result="skip"),),
        series(unknown=(A,))[:-1],
    ],
)
def test_reject_invalid_plan(rows):
    with pytest.raises(ValueError):
        judge(rows)
