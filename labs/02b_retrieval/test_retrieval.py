import pytest
from retrieval import Match, merge_hits


def test_empty_input():
    assert merge_hits((), {}) == ()


def test_no_evidence():
    assert merge_hits(["unused"], {"semantic": []}) == ()


@pytest.mark.parametrize("source", ["clause", "keyword", "semantic", "required"])
def test_any_single_source_can_recover_a_case(source):
    assert merge_hits(["A", "B"], {source: ["B"]}) == (Match("B", (source,)),)


def test_keep_every_reason_once_in_canonical_order():
    assert merge_hits(
        ["X"],
        {
            "required": ["X"],
            "semantic": ["X", "X"],
            "clause": ["X"],
            "keyword": ["X"],
        },
    ) == (Match("X", ("clause", "keyword", "semantic", "required")),)


def test_dataset_order_overrides_retrieval_order():
    ids = ["Z", "B", "A", "C"]
    hits = {"keyword": ["A", "Z"], "clause": ["C", "A"]}
    assert merge_hits(ids, hits) == (
        Match("Z", ("keyword",)),
        Match("A", ("clause", "keyword")),
        Match("C", ("clause",)),
    )
    assert ids == ["Z", "B", "A", "C"]
    assert hits == {"keyword": ["A", "Z"], "clause": ["C", "A"]}


def test_duplicate_dataset_key():
    with pytest.raises(ValueError):
        merge_hits(["A", "A"], {})


def test_stale_hit():
    with pytest.raises(ValueError):
        merge_hits(["A"], {"semantic": ["A", "removed"]})


def test_unknown_source_is_not_ignored():
    with pytest.raises(ValueError):
        merge_hits(["A"], {"unknown": ["A"]})
