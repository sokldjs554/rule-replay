from dataclasses import replace

import pytest
from detection import Sample, score_detection


def test_abstention_on_false_completion():
    claim = Sample("A", "contradicted", "unknown", True, (0, 8), (0, 8))
    result = score_detection((claim,))

    assert result.precision is None
    assert result.recall == result.f1 == 0.0
    assert result.fn == 1
    assert result.false_completions == result.missed_completions == 1
    assert result.location_rate is None


def test_location_is_independent_of_label():
    claim = Sample(
        "A",
        "contradicted",
        "contradicted",
        True,
        (0, 8),
        (0, 8),
        ("receipt", "policy"),
        ("policy", "receipt"),
    )
    rows = (
        claim,
        replace(claim, id="B", predicted_span=(0, 7)),
        replace(claim, id="C", predicted_sources=("receipt",)),
    )
    result = score_detection(rows)

    assert result.tp == 3
    assert result.precision == result.recall == result.f1 == 1.0
    assert (result.location_matches, result.locations) == (1, 3)
    assert result.location_rate == pytest.approx(1 / 3)
