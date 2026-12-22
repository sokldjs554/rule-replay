"""Hand-computed agreement and adjudication examples, independent of the implementation."""

from dataclasses import replace
from fractions import Fraction

import pytest
from return_consensus import audit_votes, finalize_key
from return_key_demo import ROWS, RULINGS

from rule_replay.holdout.return_key import Agreement, Answer, Audit, Issue, Ruling, Vote

DEMO = Audit(
    (Agreement("v7", 3, 2, 1, Fraction(0)), Agreement("v8", 3, 3, 3, Fraction(1))),
    (Issue("P2", "v7", "disagree"), Issue("P3", "v7", "deferred")),
    1,
)
KEY = (
    Answer("P1", "승인", "승인", ()),
    Answer("P2", "거절", "승인", ("v7",)),
    Answer("P3", "거절", "검토", ("v7",)),
)
OLD = Vote("X", "v7", "승인", "승인")
NEW = Vote("X", "v8", "검토", "검토")
ONE = (OLD, NEW)
CONSTANT = Audit((Agreement("v7", 1, 1, 1, None), Agreement("v8", 1, 1, 1, None)), (), 1)
DEFER = (replace(OLD, a=None, b=None), replace(NEW, b=None))
FLIP = (
    replace(OLD, b="거절"),
    replace(NEW, b="승인"),
    Vote("Y", "v7", "거절", "승인"),
    Vote("Y", "v8", "승인", "검토"),
)
MIXED = (
    Vote("D", "v7", None, "검토"),
    Vote("D", "v8", "승인", "검토"),
    Vote("A", "v7", "검토", "검토"),
    Vote("A", "v8", "승인", "승인"),
    Vote("C", "v7", "거절", "승인"),
    Vote("C", "v8", "거절", "거절"),
    Vote("B", "v7", "승인", "승인"),
    Vote("B", "v8", "검토", "검토"),
)


@pytest.mark.parametrize(
    "rows,want",
    [
        (ROWS, DEMO),
        (ONE, CONSTANT),
        (
            DEFER,
            Audit(
                (Agreement("v7", 1, 0, 0, None), Agreement("v8", 1, 0, 0, None)),
                (Issue("X", "v7", "deferred"), Issue("X", "v8", "deferred")),
                0,
            ),
        ),
        (
            FLIP,
            Audit(
                (Agreement("v7", 2, 2, 0, Fraction(-1)), Agreement("v8", 2, 2, 0, Fraction(-1))),
                (
                    Issue("X", "v7", "disagree"),
                    Issue("X", "v8", "disagree"),
                    Issue("Y", "v7", "disagree"),
                    Issue("Y", "v8", "disagree"),
                ),
                0,
            ),
        ),
        (
            MIXED,
            Audit(
                (
                    Agreement("v7", 4, 3, 2, Fraction(1, 2)),
                    Agreement("v8", 4, 4, 3, Fraction(7, 11)),
                ),
                (
                    Issue("C", "v7", "disagree"),
                    Issue("D", "v7", "deferred"),
                    Issue("D", "v8", "disagree"),
                ),
                2,
            ),
        ),
        (
            (replace(OLD, b="검토"), NEW),
            Audit(
                (Agreement("v7", 1, 1, 0, Fraction(0)), Agreement("v8", 1, 1, 1, None)),
                (Issue("X", "v7", "disagree"),),
                0,
            ),
        ),
        ((replace(OLD, order_id="x" * 40), replace(NEW, order_id="x" * 40)), CONSTANT),
    ],
)
def test_audit_examples(rows, want):
    swapped = tuple(replace(r, a=r.b, b=r.a) for r in rows)
    for data in (rows, rows[::-1], swapped):
        result = audit_votes(data)
        assert result == want
        assert type(result.agreed_orders) is int
        for part in result.versions:
            assert part.kappa is None or type(part.kappa) is Fraction
            assert type(part.total) is type(part.paired) is type(part.same) is int


@pytest.mark.parametrize(
    "bad",
    [
        None,
        (),
        [],
        list(ONE),
        (OLD,),
        (NEW,),
        (OLD, OLD),
        (*ONE, OLD),
        (*ONE, NEW),
        (*ONE, {}),
        (replace(OLD, order_id="Y"), NEW),
        (None, NEW),
        *[
            (replace(OLD, order_id=v), replace(NEW, order_id=v))
            for v in ("", "bad id", "한", "a\n", "x" * 41, None, 2, [])
        ],
        *[(OLD, replace(NEW, version=v)) for v in ("v9", "V8", 8, [], None)],
        *[(replace(OLD, a=v), NEW) for v in ("", "승인 ", "보류", "unknown", True, 1, [])],
        *[(OLD, replace(NEW, b=v)) for v in ("", "검토\n", "보류", "defer", False, 0, {})],
    ],
)
def test_audit_invalid_votes(bad):
    with pytest.raises(ValueError):
        audit_votes(bad)
    with pytest.raises(ValueError):
        finalize_key(bad, ())


BOTH = (Ruling("X", "v8", "검토", "이전 주문 적용 미정"), Ruling("X", "v7", "거절", "기한 초과"))
AGREED = (Answer("X", "승인", "검토", ()),)


@pytest.mark.parametrize(
    "rows,rulings,want",
    [
        (ROWS, RULINGS, KEY),
        (ONE, (), AGREED),
        (DEFER, BOTH, (Answer("X", "거절", "검토", ("v7", "v8")),)),
        (
            (OLD, replace(NEW, a="승인", b="거절")),
            (BOTH[0],),
            (Answer("X", "승인", "검토", ("v8",)),),
        ),
        ((replace(OLD, a=None), NEW), (BOTH[1],), (Answer("X", "거절", "검토", ("v7",)),)),
        (
            (replace(OLD, order_id="a"), replace(NEW, order_id="a"), *ONE),
            (),
            (*AGREED, Answer("a", "승인", "검토", ())),
        ),
    ],
)
def test_finalize_examples(rows, rulings, want):
    assert finalize_key(rows, rulings) == want
    assert finalize_key(rows[::-1], rulings[::-1]) == want


R, S = RULINGS


@pytest.mark.parametrize(
    "bad",
    [
        None,
        [],
        list(RULINGS),
        (),
        (R,),
        (S,),
        (R, R),
        (S, S),
        (*RULINGS, S),
        (R, {}),
        (*RULINGS, None),
        (*RULINGS, Ruling("P1", "v7", "승인", "같은 값")),
        *[(replace(R, order_id=v), S) for v in ("P1", "P2", "P4", "", "P3 ", None, True, [])],
        *[(replace(R, version=v), S) for v in ("v8", "v9", "", None, 8, [])],
        *[(replace(R, value=v), S) for v in ("보류", "승인 ", "", None, 0, True, [])],
        *[(replace(R, reason=v), S) for v in ("", "  ", "\t\n", None, 5, [], False)],
    ],
)
def test_finalize_invalid_rulings(bad):
    with pytest.raises(ValueError):
        finalize_key(ROWS, bad)
