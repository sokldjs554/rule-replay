"""Small, hand-calculated examples for the public exercise contract."""

from dataclasses import replace

import pytest
from detection import Detection, Sample, score_detection

A = Sample("A", "contradicted", "contradicted", True, (0, 9), (0, 9))
B = Sample("B", "contradicted", "unknown", True, (0, 7), (0, 7))
C = Sample("C", "supported", "contradicted", False, (2, 6), (2, 6), ("v8/a",), ("v8/a",))
D = Sample("D", "contradicted", "insufficient", False, (4, 8), (4, 7), ("v8/a",), ("v8/a",))


def test_empty():
    assert score_detection(()) == Detection(0, 0, 0, None, None, None, 0, 0, 0, 0, None)


def test_example():
    result = score_detection((A, B, C, D))
    assert result == score_detection((D, C, B, A))
    assert (result.tp, result.fp, result.fn) == (1, 1, 2)
    assert result.precision == pytest.approx(0.5)
    assert result.recall == pytest.approx(1 / 3)
    assert result.f1 == pytest.approx(0.4)
    assert (result.false_completions, result.missed_completions) == (2, 1)
    assert (result.locations, result.location_matches, result.location_rate) == (2, 1, 0.5)


def test_no_predicted_positives():
    assert score_detection((B,)) == Detection(0, 0, 1, None, 0, 0, 1, 1, 0, 0, None)


def test_no_expected_positives():
    assert score_detection((C,)) == Detection(0, 1, 0, 0, None, 0, 0, 0, 1, 1, 1)


def test_neither_positive_nor_location():
    row = replace(C, expected="non_factual", predicted="insufficient", expected_sources=())
    assert score_detection((row,)) == Detection(0, 0, 0, None, None, None, 0, 0, 0, 0, None)


@pytest.mark.parametrize("negative", ["supported", "insufficient", "unknown", "non_factual"])
def test_only_contradiction_is_positive(negative):
    result = score_detection(
        (replace(A, predicted=negative), replace(B, expected=negative, predicted="contradicted"))
    )
    assert result == Detection(0, 1, 1, 0, 0, 0, 1, 1, 0, 0, None)


@pytest.mark.parametrize(
    "sources,matches", [(("b", "a"), 1), (("a",), 0), (("a", "b", "c"), 0), ((), 0)]
)
def test_sources_are_sets(sources, matches):
    r = replace(C, expected_sources=("a", "b"), predicted_sources=sources)
    result = score_detection((r,))
    assert (result.locations, result.location_matches, result.location_rate) == (
        1,
        matches,
        matches,
    )


def test_same_span_different_claims():
    result = score_detection((A, replace(A, id="a", completed=False)))
    assert result == Detection(2, 0, 0, 1, 1, 1, 1, 0, 0, 0, None)


@pytest.mark.parametrize(
    "change",
    [
        {"id": " A "},
        {"id": " "},
        {"id": None},
        {"expected": "other"},
        {"predicted": " Supported "},
        {"completed": 1},
        {"expected_span": (-1, 3)},
        {"predicted_span": (2, 2)},
        {"expected_span": (5, 4)},
        {"predicted_span": (False, 4)},
        {"predicted_span": (0,)},
        {"expected_sources": ("a", "a")},
        {"predicted_sources": (" ",)},
        {"expected_sources": (" a",)},
        {"predicted_sources": (None,)},
        {"predicted_sources": "ab"},
    ],
)
def test_invalid(change):
    with pytest.raises(ValueError):
        score_detection((A, replace(B, **change)))
