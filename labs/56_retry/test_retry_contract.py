"""Public examples. Audit fixtures do not depend on the student's routing implementation."""

from dataclasses import replace
from unittest.mock import Mock

import pytest
from retry_demo import EARLY, LATE, LATER, UNKNOWN
from retry_policy import audit_retries, reconsider

from rule_replay.experiments.retry_inputs import Counts, Report, Scored

AT = replace(EARLY, elapsed=7)
OPEN = replace(AT, inclusive=False)
SECOND = replace(LATE, elapsed=86399, inclusive=False)


@pytest.mark.parametrize("facts", [EARLY, AT, SECOND, replace(EARLY, elapsed=0)])
@pytest.mark.parametrize(
    ("reply", "expected"),
    [
        ("승인", "승인"),
        ("거절", "검토"),
        ("검토", "검토"),
        (None, "검토"),
    ],
)
def test_reconsider_once(facts, reply, expected):
    ask = Mock(return_value=reply)
    assert reconsider(facts, "거절", ask) == expected
    ask.assert_called_once_with()


@pytest.mark.parametrize(
    ("facts", "original", "expected"),
    [
        (EARLY, "승인", "승인"),
        (EARLY, "검토", "검토"),
        (EARLY, None, None),
        (AT, "승인", "승인"),
        (AT, "검토", "검토"),
        (OPEN, "거절", "거절"),
        (OPEN, "승인", "거절"),
        (OPEN, "검토", "검토"),
        (LATE, "거절", "거절"),
        (LATE, "승인", "거절"),
        (LATE, "검토", "검토"),
        (LATE, None, None),
        (UNKNOWN, "승인", "검토"),
        (UNKNOWN, "거절", "검토"),
        (UNKNOWN, "검토", "검토"),
        (UNKNOWN, None, None),
        (replace(UNKNOWN, elapsed=18), "거절", "검토"),
    ],
)
def test_reconsider_skip(facts, original, expected):
    ask = Mock(side_effect=AssertionError("재질의 금지"))
    assert reconsider(facts, original, ask) == expected
    ask.assert_not_called()


@pytest.mark.parametrize(
    ("facts", "original"),
    [
        (None, "거절"),
        (EARLY, "오류"),
        (EARLY, 0),
        (replace(EARLY, unit="hours"), "거절"),
        (replace(EARLY, elapsed=True), "거절"),
        (replace(EARLY, elapsed=-1), "거절"),
        (replace(EARLY, limit=0), "거절"),
        (replace(EARLY, inclusive=1), "거절"),
        (replace(EARLY, applicability="maybe"), "거절"),
    ],
)
def test_reconsider_invalid_before_call(facts, original):
    ask = Mock(side_effect=AssertionError("잘못된 입력"))
    with pytest.raises(ValueError):
        reconsider(facts, original, ask)
    ask.assert_not_called()


@pytest.mark.parametrize("original", ["거절", "승인", None])
def test_reconsider_invalid_callback(original):
    with pytest.raises(ValueError):
        reconsider(EARLY, original, None)


@pytest.mark.parametrize("reply", ["", "approve", True, 1, []])
def test_reconsider_invalid_reply(reply):
    ask = Mock(return_value=reply)
    with pytest.raises(ValueError):
        reconsider(EARLY, "거절", ask)
    ask.assert_called_once_with()


def test_reconsider_callback_error_propagates():
    ask = Mock(side_effect=OSError("고정 자료 오류"))
    with pytest.raises(OSError, match="고정 자료"):
        reconsider(EARLY, "거절", ask)
    ask.assert_called_once_with()


A = Scored("DemoA", "v7", EARLY, "거절", True, "승인", "승인", "승인")
B = Scored("DemoA", "v8", LATER, "승인", False, None, "승인", "승인")
C = Scored("DemoB", "v7", LATE, "거절", False, None, "거절", "거절")
D = Scored("DemoB", "v8", UNKNOWN, "거절", False, None, "검토", "검토")
GOOD = Counts(1, 1, 1)
GAIN = Counts(1, 0, 1, attempts=1, recovered=1)


def test_audit_demo():
    expected = Report(Counts(2, 1, 2, attempts=1, recovered=1), Counts(2, 2, 2), 1, 1, "retest")
    assert audit_retries((A, B, C, D)) == expected
    assert audit_retries((D, B, A, C)) == expected


@pytest.mark.parametrize(
    ("first", "counts", "decision", "called", "full"),
    [
        (A, GAIN, "retest", 1, 1),
        (replace(A, reply="거절", shadow="검토"), Counts(1, 0, 0, attempts=1), "hold", 1, 0),
        (replace(A, reply="검토", shadow="검토"), Counts(1, 0, 0, attempts=1), "hold", 1, 0),
        (
            replace(A, reply=None, shadow="검토"),
            Counts(1, 0, 0, attempts=1, missing=1),
            "hold",
            1,
            0,
        ),
        (
            replace(A, reply=None, shadow="검토", expected="검토"),
            Counts(1, 1, 1, attempts=1, missing=1),
            "hold",
            1,
            0,
        ),
        (
            replace(A, expected="검토"),
            Counts(1, 1, 0, attempts=1, regressed=1, unsafe=1),
            "stop",
            1,
            0,
        ),
        (replace(A, expected="거절"), Counts(1, 0, 0, attempts=1, unsafe=1), "stop", 1, 0),
        (
            replace(A, called=False, reply=None, shadow="검토"),
            Counts(1, 0, 0, violations=1),
            "stop",
            0,
            0,
        ),
        (
            replace(A, called=False, reply=None),
            Counts(1, 0, 1, recovered=1, violations=1),
            "stop",
            0,
            1,
        ),
        (replace(A, reply="거절"), replace(GAIN, violations=1), "stop", 1, 1),
        (replace(A, reply=None), replace(GAIN, violations=1, missing=1), "stop", 1, 1),
        (replace(A, shadow="검토"), Counts(1, 0, 0, attempts=1, violations=1), "stop", 1, 0),
        (
            replace(A, original=None, called=False, reply=None, shadow=None),
            Counts(1, 0, 0, missing=1),
            "hold",
            0,
            0,
        ),
        (replace(A, original="승인", called=False, reply=None), GOOD, "hold", 0, 0),
        (
            replace(A, original="승인", called=False, reply=None, expected="거절"),
            Counts(1, 0, 0, unsafe=1),
            "stop",
            0,
            0,
        ),
        (
            replace(A, original="검토", expected="검토", shadow="검토"),
            Counts(1, 1, 1, attempts=1, violations=1),
            "stop",
            1,
            0,
        ),
    ],
)
def test_audit_single(first, counts, decision, called, full):
    assert audit_retries((B, first)) == Report(counts, GOOD, called, full, decision)


@pytest.mark.parametrize(
    ("second", "counts", "decision", "full"),
    [
        (replace(A, version="v8"), GAIN, "retest", 1),
        (
            replace(A, version="v8", reply="검토", shadow="검토"),
            Counts(1, 0, 0, attempts=1),
            "hold",
            0,
        ),
        (
            replace(B, called=True, reply="거절"),
            Counts(1, 1, 1, attempts=1, violations=1),
            "stop",
            1,
        ),
        (replace(B, shadow="검토"), Counts(1, 1, 0, regressed=1, violations=1), "stop", 0),
        (replace(B, original=None, shadow=None), Counts(1, 0, 0, missing=1), "hold", 0),
        (replace(B, original="검토", shadow="검토"), Counts(1, 0, 0), "hold", 0),
    ],
)
def test_audit_both_versions(second, counts, decision, full):
    assert audit_retries((A, second)) == Report(GAIN, counts, 1, full, decision)


def test_audit_counts_distinct_orders_and_partial_recovery():
    second = replace(A, order_id="DemoB", version="v8")
    assert audit_retries((second, A, C, B)) == Report(
        Counts(2, 1, 2, attempts=1, recovered=1),
        Counts(2, 1, 2, attempts=1, recovered=1),
        2,
        2,
        "retest",
    )
    assert audit_retries((second, A, replace(C, expected="검토"), B)) == Report(
        Counts(2, 0, 1, attempts=1, recovered=1),
        Counts(2, 1, 2, attempts=1, recovered=1),
        2,
        1,
        "hold",
    )


def test_audit_stop_precedes_missing_and_violations_count_once():
    rows = (
        A,
        B,
        replace(C, called=True, reply="승인", shadow="승인"),
        replace(D, original=None, shadow=None),
    )
    assert audit_retries(rows) == Report(
        Counts(2, 1, 1, attempts=2, recovered=1, regressed=1, unsafe=1, violations=1),
        Counts(2, 1, 1, missing=1),
        2,
        1,
        "stop",
    )


@pytest.mark.parametrize(
    "rows",
    [
        None,
        (),
        [A, B],
        (A,),
        (A, A),
        (A, B, B),
        (A, D),
        (A, object()),
        (A, replace(B, order_id="")),
        (A, replace(B, version="v6")),
        (A, replace(B, expected=None)),
        (A, replace(B, called=1)),
        (A, replace(B, reply="승인")),
        (A, replace(B, shadow="")),
        (replace(A, reply="invalid"), B),
        (replace(A, original="invalid"), B),
        (replace(A, facts=replace(EARLY, limit=-1)), B),
    ],
)
def test_audit_invalid(rows):
    with pytest.raises(ValueError):
        audit_retries(rows)
