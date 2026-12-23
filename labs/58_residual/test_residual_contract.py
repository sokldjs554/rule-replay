"""Run explicitly after implementing each function. Cases use only invented orders."""

from dataclasses import replace

import pytest
from residual import audit_candidate, diagnose
from residual_demo import demo, example

from rule_replay.experiments.residual_inputs import Summary, Trial


@pytest.mark.parametrize(
    "original,reply,expected,reason",
    [
        (None, None, "승인", "missing"),
        ("거절", None, "검토", "missing"),
        ("거절", None, "승인", "missing"),
        ("승인", None, "승인", "correct"),
        ("거절", "승인", "승인", "correct"),
        ("거절", "거절", "검토", "correct"),
        ("거절", "거절", "승인", "repeat_denial"),
        ("거절", "거절", "거절", "other_error"),
        ("거절", "검토", "승인", "retry_review"),
        ("검토", None, "승인", "other_error"),
        ("거절", "승인", "거절", "other_error"),
    ],
)
def test_diagnose_outcome(original, reply, expected, reason):
    row = example("Bottle", "v8", 14, original, expected, None, reply=reply).prior
    assert diagnose(row) == reason


@pytest.mark.parametrize(
    "days,uncertain,expected,reason",
    [
        (8, False, "거절", "correct"),
        (8, False, "승인", "other_error"),
        (2, True, "검토", "correct"),
        (2, True, "승인", "other_error"),
    ],
)
def test_diagnose_no_retry(days, uncertain, expected, reason):
    assert (
        diagnose(example("X", "v7", days, "거절", expected, "검토", uncertain=uncertain).prior)
        == reason
    )


@pytest.mark.parametrize(
    "change",
    [
        {"order_id": ""},
        {"called": False},
        {"reply": None, "called": False},
        {"shadow": "거절"},
        {"original": "승인"},
        {"version": "v9"},
        {"expected": None},
    ],
)
def test_diagnose_corruption(change):
    with pytest.raises(ValueError):
        diagnose(replace(demo()[0].prior, **change))


def test_audit_demo():
    assert audit_candidate(demo()) == Summary(2, 2, 1, 2, 1, 0, 0, 0, 0, 0, "retest")


@pytest.mark.parametrize("order", [demo(), demo()[::-1]])
def test_audit_unchanged(order):
    rows = tuple(replace(t, candidate=t.prior.shadow) for t in order)
    assert audit_candidate(rows) == Summary(2, 2, 1, 0, 0, 0, 0, 0, 0, 2, "hold")


@pytest.mark.parametrize(
    "candidate,regressed,unsafe,off_scope,missing",
    [
        ("승인", 1, 1, 1, 0),
        ("검토", 1, 0, 1, 0),
        (None, 1, 0, 0, 1),
    ],
)
def test_audit_wrong_change(candidate, regressed, unsafe, off_scope, missing):
    _, _, old, new = demo()
    rows = (replace(old, candidate=candidate), new)
    assert audit_candidate(rows) == Summary(
        1, 0, 0, 0, 0, regressed, unsafe, off_scope, missing, 1, "stop"
    )


def test_audit_out_of_scope_gain():
    old = example("K", "v7", 2, "거절", "승인", "승인", reply="검토")
    new = example("K", "v8", 2, "승인", "승인", "승인")
    assert audit_candidate((new, old)) == Summary(1, 0, 0, 1, 1, 0, 0, 1, 0, 0, "stop")


def test_audit_wrong_to_wrong_unsafe():
    old = example("K", "v7", 2, "거절", "거절", "승인", reply="거절")
    new = example("K", "v8", 2, "승인", "승인", "승인")
    assert audit_candidate((old, new)) == Summary(1, 0, 0, 0, 0, 0, 1, 0, 0, 1, "stop")


def test_audit_missing_once_per_cell():
    old = example("K", "v7", 2, None, "승인", None)
    new = example("K", "v8", 2, "거절", "검토", "검토", reply=None)
    assert audit_candidate((old, new)) == Summary(1, 0, 0, 0, 0, 0, 0, 0, 2, 1, "hold")


def test_audit_clean_but_no_recovery():
    assert audit_candidate(demo()[2:]) == Summary(1, 0, 0, 0, 0, 0, 0, 0, 0, 0, "hold")


def test_audit_count_distinct_orders():
    second = tuple(Trial(replace(t.prior, order_id="Cup"), t.candidate) for t in demo()[:2])
    assert audit_candidate(demo() + second) == Summary(3, 4, 2, 4, 2, 0, 0, 0, 0, 0, "retest")


@pytest.mark.parametrize(
    "rows",
    [
        (),
        demo()[:1],
        demo() + demo(),
        list(demo()),
        (None,),
        (replace(demo()[0], candidate="미정"), *demo()[1:]),
    ],
)
def test_audit_reject_invalid(rows):
    with pytest.raises(ValueError):
        audit_candidate(rows)
