"""Static input/output examples for the learner's pair and pool functions."""

from dataclasses import replace

import pytest
from return_split import compare_orders, screen_pool

from rule_replay.holdout.return_pool import Link, Sample, Screening

STAMP = "a1" * 32
H = Sample("H", "history", "paid", STAMP, "ABCDE")
A = Sample("A", "candidate", "new", None, "ABCDF")
B = Sample("B", "candidate", "newer", None, "ZBCDF")
C = Sample("C", "candidate", "own", None, "바람개비")
AB = Link("A", "B", (), 3, 8)
AH = Link("A", "H", (), 3, 8)
BH = Link("B", "H", (), 2, 8)


@pytest.mark.parametrize(
    "a,b,want",
    [
        (H, A, AH),
        (A, B, AB),
        (B, H, BH),
        (C, A, Link("A", "C", (), 0, 7)),
        (H, replace(A, family=H.family), replace(AH, reasons=("family",))),
        (H, replace(A, timeline=STAMP), replace(AH, reasons=("timeline",))),
        (
            H,
            replace(A, timeline=STAMP, family=H.family, question="바나나"),
            Link("A", "H", ("family", "timeline"), 0, 6),
        ),
        (H, replace(A, question=" Ａb.C-D_e! "), Link("A", "H", ("text",), 4, 8)),
        (
            H,
            replace(A, family="paid", timeline=STAMP, question="AbcDe"),
            Link("A", "H", ("family", "timeline", "text"), 4, 8),
        ),
        (replace(A, question="aBaBa"), replace(B, question="baBa"), Link("A", "B", (), 2, 4)),
        (replace(A, question="aa"), replace(B, question="aaaa"), Link("A", "B", (), 1, 2)),
        (
            replace(A, question="반품 ７일"),
            replace(B, question="반품7일!"),
            Link("A", "B", ("text",), 3, 6),
        ),
        (
            replace(A, question="반품 7일"),
            replace(B, question="반품 8일"),
            Link("A", "B", (), 1, 6),
        ),
        (
            replace(A, question="straße"),
            replace(B, question="STRASSE"),
            Link("A", "B", ("text",), 6, 12),
        ),
        (replace(A, question="xy"), replace(B, question="yx"), Link("A", "B", (), 0, 2)),
        (replace(A, question="aaBb"), replace(B, question="abba"), Link("A", "B", (), 2, 6)),
        (
            replace(A, question="가 나", family="Case"),
            replace(B, question="가나", family="case"),
            Link("A", "B", ("text",), 1, 2),
        ),
        (
            H,
            replace(H, id="h", family="paid2", timeline="b" * 64),
            Link("H", "h", ("text",), 4, 8),
        ),
        (replace(A, id="r2"), replace(B, id="r10"), Link("r10", "r2", (), 3, 8)),
        (replace(A, question="a-b/c"), replace(B, question="Xabc"), Link("A", "B", (), 2, 5)),
    ],
)
def test_compare_examples(a, b, want):
    for x, y in ((a, b), (b, a)):
        result = compare_orders(x, y)
        assert result == want
        assert type(result.common) is type(result.total) is int


@pytest.mark.parametrize(
    "bad",
    [
        None,
        {},
        True,
        replace(A, id=""),
        replace(A, id="x" * 41),
        replace(A, id="a\n"),
        replace(A, id="q/1"),
        replace(A, id="가"),
        replace(A, id=1),
        replace(A, id=H.id),
        replace(A, side="dev"),
        replace(A, side=[]),
        replace(A, family=""),
        replace(A, family=None),
        replace(A, family="a b"),
        replace(A, family="Q" * 41),
        replace(A, timeline="0" * 63),
        replace(A, timeline="A" * 64),
        replace(A, timeline="g" * 64),
        replace(A, timeline="a" * 64 + "\n"),
        replace(A, timeline=1),
        replace(A, timeline=""),
        replace(A, question=[]),
        replace(A, question=""),
        replace(A, question="!?_\t"),
        replace(A, question="한!"),
        replace(A, question="x" * 401),
    ],
)
def test_compare_invalid(bad):
    with pytest.raises(ValueError):
        compare_orders(bad, H)
    with pytest.raises(ValueError):
        compare_orders(H, bad)


CLEAR = Screening((), (), ("A",), (), (), "eligible")
SOFT = Screening((), ("A",), (), (("A", "H"),), (AH,), "review")
FAMILY = replace(A, family=H.family)
HARD = replace(AH, reasons=("family",))
BRIDGE = Screening(("A",), ("B",), ("C",), (("A", "B", "H"),), (AB, HARD), "blocked")
EXACT = replace(C, question="ＡＢＣＤＥ")
CH = Link("C", "H", ("text",), 4, 8)
X = replace(C, id="X", family="own2", question="바람개비.")


@pytest.mark.parametrize(
    "rows,threshold,want",
    [
        ((H, A), 85, CLEAR),
        ((H, A), 76, CLEAR),
        ((H, A), 75, SOFT),
        ((H, A), 1, SOFT),
        ((H, FAMILY), 100, Screening(("A",), (), (), (("A", "H"),), (HARD,), "blocked")),
        ((H, EXACT), 100, Screening(("C",), (), (), (("C", "H"),), (CH,), "blocked")),
        (
            (H, A, B, C),
            75,
            Screening((), ("A", "B"), ("C",), (("A", "B", "H"),), (AB, AH), "review"),
        ),
        (
            (H, A, B, C),
            50,
            Screening((), ("A", "B"), ("C",), (("A", "B", "H"),), (AB, AH, BH), "review"),
        ),
        ((H, FAMILY, B, C), 75, BRIDGE),
        (
            (H, C, X),
            85,
            Screening(
                ("C", "X"), (), (), (("C", "X"),), (Link("C", "X", ("text",), 3, 6),), "blocked"
            ),
        ),
        (
            (H, A, C, X),
            75,
            Screening(
                ("C", "X"),
                ("A",),
                (),
                (("A", "H"), ("C", "X")),
                (AH, Link("C", "X", ("text",), 3, 6)),
                "blocked",
            ),
        ),
        ((H, replace(H, id="K"), A), 85, CLEAR),
        (
            (H, replace(A, question="aa"), replace(B, question="aaa")),
            100,
            Screening((), ("A", "B"), (), (("A", "B"),), (Link("A", "B", (), 1, 2),), "review"),
        ),
        (
            (H, replace(A, question="ab")),
            40,
            Screening((), ("A",), (), (("A", "H"),), (Link("A", "H", (), 1, 5),), "review"),
        ),
        ((replace(H, question="ab"), replace(A, question="abc")), 67, CLEAR),
        (
            (replace(H, question="ab"), replace(A, question="abc")),
            66,
            Screening((), ("A",), (), (("A", "H"),), (Link("A", "H", (), 1, 3),), "review"),
        ),
        (
            (H, replace(A, question="학교", timeline=STAMP)),
            100,
            Screening(
                ("A",), (), (), (("A", "H"),), (Link("A", "H", ("timeline",), 0, 5),), "blocked"
            ),
        ),
        ((H, replace(A, id="x" * 40, question="가" * 400)), 1, replace(CLEAR, clear=("x" * 40,))),
    ],
)
def test_screen_examples(rows, threshold, want):
    assert screen_pool(rows, threshold) == want
    assert screen_pool(rows[::-1], threshold) == want
    if threshold == 85:
        assert screen_pool(rows) == want


@pytest.mark.parametrize("value", [0, 101, -1, True, False, None, "85", 85.0, []])
def test_screen_invalid_threshold(value):
    with pytest.raises(ValueError):
        screen_pool((H, A), value)


@pytest.mark.parametrize(
    "bad",
    [
        None,
        [],
        [H, A],
        {},
        (),
        (H,),
        (A,),
        (A, B),
        (H, replace(H, id="Z")),
        (H, H, A),
        (H, A, A),
        (H, replace(A, id="H")),
        (H, A, {}),
        (H, FAMILY, None),
        (H, FAMILY, replace(B, question="!")),
        (H, A, replace(H, id="Z", timeline="bad")),
        (H, A, replace(B, family=False)),
        (H, replace(A, side="other")),
    ],
)
def test_screen_invalid_rows(bad):
    with pytest.raises(ValueError):
        screen_pool(bad)
