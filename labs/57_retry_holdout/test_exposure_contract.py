"""Public numerical examples only. No private questions, answers, or model responses."""

from dataclasses import replace

import pytest
from exposure import audit_holdout, classify_exposure
from exposure_demo import CANDIDATES, HISTORY, days, fresh

from rule_replay.holdout.retry_pool import STRATA, Coverage, Profile, Report

A, B, PARTIAL, C = HISTORY
MIX = Profile(A.v7, B.v8)
OTHER = days(19)
BASE = (
    Coverage(STRATA[0], 1, 1, paired=1),
    Coverage(STRATA[1], 1, 1, paired=1),
    Coverage(STRATA[2], 1, 1, v7_only=1),
    Coverage(STRATA[3], 1, 1, v7_only=1),
    Coverage(STRATA[4], 1, 1, paired=1),
    Coverage(STRATA[5], 1, 1, unseen=1),
)


@pytest.mark.parametrize(
    ("past", "target", "expected"),
    [
        (HISTORY, A, "paired"),
        (HISTORY, C, "paired"),
        (HISTORY, days(17), "v7_only"),
        (HISTORY, days(4, transition=True), "v7_only"),
        (HISTORY, days(19), "unseen"),
        (HISTORY, fresh(172801), "unseen"),
        (HISTORY, MIX, "recombined"),
        (HISTORY, Profile(OTHER.v7, B.v8), "v8_only"),
        ((A, A), A, "paired"),
        ((PARTIAL,), days(17), "v7_only"),
        ((A,), Profile(A.v8, A.v7), "unseen"),
        ((A,), Profile(A.v8, A.v8), "v8_only"),
        ((PARTIAL, B), Profile(PARTIAL.v7, B.v8), "recombined"),
        ((MIX, B, A), A, "paired"),
        ((A, B, MIX), MIX, "paired"),
        ((A, B), Profile(B.v7, A.v8), "recombined"),
        ((Profile(A.v7, None),), A, "v7_only"),
        ((A,), Profile(A.v7, A.v7), "v7_only"),
        ((C,), fresh(172799), "unseen"),
    ],
)
def test_classify_examples(past, target, expected):
    assert classify_exposure(past, target) == expected
    assert classify_exposure(past[::-1], target) == expected


@pytest.mark.parametrize(
    "patch",
    [
        {"elapsed": 5},
        {"limit": 17},
        {"unit": "seconds"},
        {"inclusive": False},
        {"applicability": "uncertain"},
    ],
)
@pytest.mark.parametrize("side", ["v7", "v8"])
def test_classify_each_field(patch, side):
    target = replace(A, **{side: replace(getattr(A, side), **patch)})
    assert classify_exposure((A,), target) == ("v8_only" if side == "v7" else "v7_only")


@pytest.mark.parametrize(
    ("history", "target"),
    [
        (None, A),
        ((), A),
        ([A], A),
        ((A, None), A),
        ((A, A.v7), A),
        (HISTORY, None),
        (HISTORY, A.v8),
        (HISTORY, PARTIAL),
        ((Profile(None, B.v8),), A),
        (HISTORY, Profile(A.v7, replace(B.v8, limit=0))),
        ((A, Profile(A.v7, replace(B.v8, inclusive=1))), A),
        ((Profile(replace(A.v7, elapsed=True), None),), A),
    ],
)
def test_classify_invalid(history, target):
    with pytest.raises(ValueError):
        classify_exposure(history, target)


def test_audit_demo():
    expected = Report(BASE, 0, 0, 3, 3, "ready")
    assert audit_holdout(HISTORY, CANDIDATES, 1) == expected
    assert audit_holdout(HISTORY[::-1], CANDIDATES[::-1], 1) == expected


def test_audit_full_quota_counts_rows_and_distinct_facts():
    rows = tuple(replace(c, order_id=f"{c.order_id}_{i}") for i in range(8) for c in CANDIDATES)
    groups = (
        Coverage(STRATA[0], 8, 1, paired=8),
        Coverage(STRATA[1], 8, 1, paired=8),
        Coverage(STRATA[2], 8, 1, v7_only=8),
        Coverage(STRATA[3], 8, 1, v7_only=8),
        Coverage(STRATA[4], 8, 1, paired=8),
        Coverage(STRATA[5], 8, 1, unseen=8),
    )
    assert audit_holdout(HISTORY, rows) == Report(groups, 0, 0, 24, 3, "ready")


def test_audit_no_new_v8_despite_complete_quota():
    past = HISTORY + tuple(c.profile for c in CANDIDATES)
    expected = tuple(Coverage(group, 1, 1, paired=1) for group in STRATA)
    assert audit_holdout(past, CANDIDATES, 1) == Report(expected, 0, 0, 0, 0, "incomplete")


def test_audit_new_pair_is_not_necessarily_a_new_v8():
    # Synthetic feature combinations deliberately separate order pairing and version membership.
    past = tuple(
        Profile(r.profile.v7 if i < 5 else OTHER.v7, r.profile.v8)
        for i, r in enumerate(CANDIDATES)
    )
    groups = tuple(Coverage(g, 1, 1, paired=1) for g in STRATA[:-1]) + (
        Coverage(STRATA[-1], 1, 1, v8_only=1),
    )
    assert audit_holdout(past, CANDIDATES, 1) == Report(groups, 0, 0, 0, 0, "incomplete")


def test_audit_same_group_all_exposures_and_frozen_history():
    profiles = (A, MIX, Profile(A.v7, OTHER.v8), Profile(OTHER.v7, A.v8), OTHER, OTHER)
    rows = tuple(
        replace(CANDIDATES[0], order_id=f"X{i}", profile=p) for i, p in enumerate(profiles)
    )
    groups = (
        Coverage(STRATA[0], 6, 5, paired=1, recombined=1, v7_only=1, v8_only=1, unseen=2),
        *(Coverage(g, 0, 0) for g in STRATA[1:]),
    )
    assert audit_holdout((A, B), rows, 1) == Report(groups, 0, 0, 3, 1, "incomplete")


def test_audit_distinct_novel_values_across_groups():
    rows = (
        *CANDIDATES[:-1],
        replace(CANDIDATES[-1], profile=Profile(OTHER.v7, CANDIDATES[2].profile.v8)),
    )
    assert audit_holdout(HISTORY, rows, 1) == Report(BASE, 0, 0, 3, 2, "ready")


@pytest.mark.parametrize(
    ("first", "last", "quota", "blocked", "review", "decision"),
    [
        ("clear", "clear", 1, 0, 0, "ready"),
        ("clear", "clear", 2, 0, 0, "incomplete"),
        ("clear", "review", 1, 0, 1, "review"),
        ("review", "review", 1, 0, 2, "review"),
        ("review", "clear", 2, 0, 1, "review"),
        ("blocked", "clear", 2, 1, 0, "blocked"),
        ("clear", "blocked", 1, 1, 0, "blocked"),
        ("review", "blocked", 2, 1, 1, "blocked"),
        ("blocked", "review", 1, 1, 1, "blocked"),
        ("blocked", "blocked", 1, 2, 0, "blocked"),
    ],
)
def test_audit_priority_and_all_candidates(first, last, quota, blocked, review, decision):
    rows = (
        replace(CANDIDATES[0], status=first),
        *CANDIDATES[1:-1],
        replace(CANDIDATES[-1], status=last),
    )
    assert audit_holdout(HISTORY, rows, quota) == Report(BASE, blocked, review, 3, 3, decision)


@pytest.mark.parametrize("i", range(6))
def test_audit_missing_group(i):
    rows = CANDIDATES[:i] + CANDIDATES[i + 1 :]
    result = audit_holdout(HISTORY, rows, 1)
    assert result.decision == "incomplete"
    assert result.groups == (*BASE[:i], Coverage(STRATA[i], 0, 0), *BASE[i + 1 :])
    assert result.release_evidence is False


def test_audit_no_surplus_or_compensation():
    extra = replace(CANDIDATES[0], order_id="Extra")
    for rows in ((*CANDIDATES, extra), (*CANDIDATES[:-1], extra)):
        assert audit_holdout(HISTORY, rows, 1).decision == "incomplete"


@pytest.mark.parametrize("quota", [None, False, True, -2, 0, 1.0, "1"])
def test_audit_bad_quota(quota):
    with pytest.raises(ValueError):
        audit_holdout(HISTORY, CANDIDATES, quota)


@pytest.mark.parametrize(
    "rows",
    [
        None,
        (),
        [],
        list(CANDIDATES),
        (A,),
        (*CANDIDATES, None),
        (*CANDIDATES, CANDIDATES[0]),
        (replace(CANDIDATES[0], order_id="a a"),),
        (replace(CANDIDATES[0], order_id="x" * 41),),
        (replace(CANDIDATES[0], status="ready"),),
        (replace(CANDIDATES[0], group="other"),),
        (replace(CANDIDATES[0], profile=PARTIAL),),
        (*CANDIDATES, replace(CANDIDATES[0], order_id="x", profile=None, status="blocked")),
        (replace(CANDIDATES[0], status="blocked"), replace(CANDIDATES[1], profile=PARTIAL)),
    ],
)
def test_audit_invalid(rows):
    with pytest.raises(ValueError):
        audit_holdout(HISTORY, rows, 1)


@pytest.mark.parametrize("history", [None, [], (), (None,), (A, B.v8)])
def test_audit_invalid_history(history):
    with pytest.raises(ValueError):
        audit_holdout(history, CANDIDATES, 1)
