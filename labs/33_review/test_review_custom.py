from review_blocks import Block, review_blocks

from rule_replay.holdout.trace_review import ReviewedPair


def test_pending_reaches_both_groups_without_joining():
    rows = (
        ReviewedPair("T12", "T21", "same", "different"),
        ReviewedPair("T22", "T21", "same", "same"),
        ReviewedPair("T11", "T12", "same", "same"),
    )
    assert review_blocks(rows) == (
        Block(("T11", "T12"), "pending"),
        Block(("T21", "T22"), "pending"),
    )


def test_conflict_takes_priority_over_pending():
    rows = (
        ReviewedPair("R41", "R42", "same", "same"),
        ReviewedPair("R42", "R43", "same", "same"),
        ReviewedPair("R43", "R41", "different", "different"),
        ReviewedPair("R42", "R50", "unsure", "same"),
    )
    assert review_blocks(rows) == (
        Block(("R41", "R42", "R43"), "conflict"),
        Block(("R50",), "pending"),
    )
