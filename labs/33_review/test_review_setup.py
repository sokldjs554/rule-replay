from review_blocks import Block
from review_demo import SAMPLE

from rule_replay.holdout.trace_review import ReviewedPair, load, render


def test_synthetic_examples():
    assert len(SAMPLE) == 6
    assert SAMPLE[0] == ReviewedPair("A", "B", "same", "same")


def test_block_shape():
    assert Block(("A", "B"), "same").members == ("A", "B")


def test_no_private_files_required():
    data = load()
    assert data.scope == "demo" and len(data.pairs) == 6
    assert render(data, "A") != render(data, "B")
