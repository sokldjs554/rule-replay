import pytest
from review_blocks import Block, pair_decision, review_blocks
from review_demo import SAMPLE

from rule_replay.holdout.trace_review import ReviewedPair


@pytest.mark.parametrize(
    ("a", "b", "expected"),
    [
        ("same", "same", "same"),
        ("same", "different", "pending"),
        ("same", "unsure", "pending"),
        ("different", "same", "pending"),
        ("different", "different", "different"),
        ("different", "unsure", "pending"),
        ("unsure", "same", "pending"),
        ("unsure", "different", "pending"),
        ("unsure", "unsure", "pending"),
    ],
)
def test_pair_decision(a, b, expected):
    assert pair_decision(a, b) == expected


@pytest.mark.parametrize("bad", ["", " same", "SAME", "pending", "different ", None, 1, False, []])
def test_invalid_vote(bad):
    with pytest.raises(ValueError):
        pair_decision(bad, "unsure")
    with pytest.raises(ValueError):
        pair_decision("different", bad)


def same(a, b):
    return ReviewedPair(a, b, "same", "same")


def different(a, b):
    return ReviewedPair(a, b, "different", "different")


def unsure(a, b):
    return ReviewedPair(a, b, "unsure", "unsure")


@pytest.mark.parametrize(
    ("rows", "expected"),
    [
        ((), ()),
        ((different("A", "B"),), ()),
        ((different("A", "B"), different("B", "C")), ()),
        ((same("B", "A"),), (Block(("A", "B"), "same"),)),
        ((unsure("A", "B"),), (Block(("A",), "pending"), Block(("B",), "pending"))),
        (
            (ReviewedPair("B", "A", "same", "different"),),
            (Block(("A",), "pending"), Block(("B",), "pending")),
        ),
        ((same("C", "A"), same("B", "C")), (Block(("A", "B", "C"), "same"),)),
        ((same("A", "B"), same("B", "C"), same("C", "A")), (Block(("A", "B", "C"), "same"),)),
        (
            (same("C", "A"), same("B", "C"), different("B", "A")),
            (Block(("A", "B", "C"), "conflict"),),
        ),
        ((same("C", "A"), same("B", "C"), unsure("B", "A")), (Block(("A", "B", "C"), "pending"),)),
        (
            (same("C", "D"), different("C", "F"), same("E", "F")),
            (Block(("C", "D"), "same"), Block(("E", "F"), "same")),
        ),
        (
            (same("10", "2"), same("1", "a"), different("z", "1")),
            (Block(("1", "a"), "same"), Block(("10", "2"), "same")),
        ),
        (
            SAMPLE,
            (
                Block(("A", "B", "C"), "conflict"),
                Block(("D",), "pending"),
                Block(("E",), "pending"),
                Block(("F", "G"), "same"),
            ),
        ),
    ],
)
def test_review_groups(rows, expected):
    snapshot = tuple((r.left, r.right, r.a, r.b) for r in rows)
    assert review_blocks(rows) == expected
    assert snapshot == tuple((r.left, r.right, r.a, r.b) for r in rows)
    swapped = tuple(ReviewedPair(r.right, r.left, r.b, r.a) for r in rows[::-1])
    assert review_blocks(swapped) == expected


@pytest.mark.parametrize(
    "bad",
    [
        (same("", "A"),),
        (different("B", " "),),
        (same(" A", "B"),),
        (same("A", "B\t"),),
        (same(None, "A"),),
        (same("B", 42),),
        (unsure("A", "A"),),
        (different("A", "B"), same("A", "B")),
        (same("A", "B"), same("B", "A")),
        (different("x", "y"), different("x", "y")),
        (same("a", "b"), ReviewedPair("x", "y", "unknown", "same")),
        (ReviewedPair("x", "y", "different", ""),),
    ],
)
def test_invalid_rows(bad):
    with pytest.raises(ValueError):
        review_blocks(bad)


def test_long_transitive_path():
    ids = tuple(f"R{i:04}" for i in range(3001))
    rows = tuple(same(ids[i], ids[i + 1]) for i in range(3000))
    assert review_blocks(rows + (different(ids[-1], ids[0]),)) == (Block(ids, "conflict"),)
