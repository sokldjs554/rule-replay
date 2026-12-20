"""Public, hand-written expectations. No private IDs or predicted answers."""

import pytest
from answer_key import audit_labels, build_key
from key_demo import ROWS, RULINGS

from rule_replay.holdout.trace_key import Cell, Issue, Ruling, Votes

TRIP = Votes("T", "trip", "resolved", "resolved")
USES = Votes("C", "uses", (), (), (1, 4, 7))
ERASE = Votes("C", "erasure", "unknown", "unknown")


def test_sample_issues():
    assert audit_labels(ROWS[::-1]) == (
        Issue("C1", "uses", "disagree"),
        Issue("T1", "trip", "deferred"),
    )


def test_sample_key():
    expected = (
        Cell("C1", "erasure", "verified", "agreement"),
        Cell("C1", "uses", (4,), "ruling"),
        Cell("T1", "trip", "pending", "ruling"),
        Cell("T2", "trip", "unknown", "agreement"),
    )
    assert build_key(ROWS, RULINGS) == expected
    assert build_key(ROWS[::-1], RULINGS[::-1]) == expected


@pytest.mark.parametrize("value", ["pending", "resolved", "unknown", "violation"])
def test_complete_trip_labels(value):
    rows = (Votes("T", "trip", value, value),)
    assert audit_labels(rows) == ()
    assert build_key(rows, ()) == (Cell("T", "trip", value, "agreement"),)


@pytest.mark.parametrize("value", ["verified", "unknown", "violation"])
def test_preserve_empty_and_concrete_erasure(value):
    rows = (USES, Votes("C", "erasure", value, value))
    assert audit_labels(rows) == ()
    assert build_key(rows, ()) == (
        Cell("C", "erasure", value, "agreement"),
        Cell("C", "uses", (), "agreement"),
    )


@pytest.mark.parametrize(
    ("a", "b", "reason"),
    [
        (None, None, "deferred"),
        (None, (), "deferred"),
        ((1,), None, "deferred"),
        ((1, 7), (4, 7), "disagree"),
        ((), (1,), "disagree"),
    ],
)
def test_uses_are_one_field_and_ruling_can_be_new(a, b, reason):
    rows = (Votes("C", "uses", a, b, (1, 4, 7)), ERASE)
    assert audit_labels(rows) == (Issue("C", "uses", reason),)
    assert build_key(rows, (Ruling("C", "uses", (1, 4), "check"),)) == (
        Cell("C", "erasure", "unknown", "agreement"),
        Cell("C", "uses", (1, 4), "ruling"),
    )


def test_split_opinion_and_deferred_are_independent():
    rows = (Votes("C", "erasure", None, None), Votes("C", "uses", (2,), (3,), (2, 3)))
    assert audit_labels(rows) == (
        Issue("C", "erasure", "deferred"),
        Issue("C", "uses", "disagree"),
    )
    assert build_key(
        rows, (Ruling("C", "uses", (), "기록"), Ruling("C", "erasure", "unknown", "조회 실패"))
    ) == (Cell("C", "erasure", "unknown", "ruling"), Cell("C", "uses", (), "ruling"))


def test_empty_eligible_and_stable_lexical_sort():
    rows = (
        Votes("2", "uses", (), ()),
        Votes("2", "erasure", "verified", "verified"),
        Votes("10", "trip", "pending", "pending"),
    )
    assert build_key(rows, ()) == (
        Cell("10", "trip", "pending", "agreement"),
        Cell("2", "erasure", "verified", "agreement"),
        Cell("2", "uses", (), "agreement"),
    )


@pytest.mark.parametrize(
    "rows",
    [
        (),
        (TRIP, TRIP),
        (USES,),
        (ERASE,),
        (USES, ERASE, USES),
        (Votes("C", "trip", "unknown", "unknown"), USES, ERASE),
        (Votes("T", "other", None, None),),
        (Votes("T", "trip", "resolved", "verified"),),
        (Votes("T", "trip", "unknown", " unknown"),),
        (Votes("T", "trip", None, False),),
        (Votes("T", "trip", "resolved", "resolved", (1,)),),
        (Votes("C", "erasure", "pending", "verified"), USES),
        (Votes("C", "erasure", "unknown", "unknown", (2,)), USES),
        (Votes("", "trip", None, None),),
        (Votes(" A", "trip", None, None),),
        (Votes("B\t", "trip", None, None),),
        (Votes(123, "trip", None, None),),
    ],
)
def test_bad_row_layout_or_label(rows):
    with pytest.raises(ValueError):
        audit_labels(rows)
    with pytest.raises(ValueError):
        build_key(rows, ())


@pytest.mark.parametrize(
    ("value", "eligible"),
    [
        ((1, 1), (1,)),
        ((2, 1), (1, 2)),
        ((3,), (1, 2)),
        ((True,), (1,)),
        ((1.0,), (1,)),
        ([1], (1,)),
        ("unknown", (1,)),
        ((), (1, 1)),
        ((), (2, 1)),
        ((), (0,)),
        ((), (-2,)),
        ((), (True,)),
        ((), [1]),
        ((), (1.0,)),
    ],
)
def test_invalid_uses_on_either_side(value, eligible):
    for a, b in ((value, None), (None, value)):
        with pytest.raises(ValueError):
            audit_labels((ERASE, Votes("C", "uses", a, b, eligible)))


@pytest.mark.parametrize(
    "rulings",
    [
        (),
        (RULINGS[0],),
        (*RULINGS, RULINGS[0]),
        (*RULINGS, Ruling("Z", "trip", "pending", "기록")),
        (*RULINGS, Ruling("T2", "trip", "unknown", "기록")),
        (*RULINGS, Ruling("C1", "erasure", "violation", "기록")),
        (RULINGS[0], Ruling("C1", "uses", (4,), "  ")),
        (RULINGS[0], Ruling("C1", "uses", (4,), None)),
        (RULINGS[0], Ruling("C1", "uses", None, "기록")),
        (RULINGS[0], Ruling("C1", "uses", (2,), "기록")),
        (RULINGS[0], Ruling("C1", "uses", (4, 4), "기록")),
        (RULINGS[0], Ruling("C1", "uses", (7, 3), "기록")),
        (RULINGS[0], Ruling("C1", "uses", (4.0,), "기록")),
        (RULINGS[1], Ruling("T1", "trip", "verified", "기록")),
        (RULINGS[1], Ruling("T1", "trip", None, "기록")),
    ],
)
def test_rulings_are_exact_and_final(rulings):
    with pytest.raises(ValueError):
        build_key(ROWS, rulings)
