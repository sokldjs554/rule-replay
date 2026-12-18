"""공개 검증 예제. 기대값은 고정된 작은 표에서 직접 계산했다."""

import pytest
from confusion import LABELS, Metrics, Sample, score_verdicts

ZERO = (0,) * 8


def test_empty():
    assert score_verdicts(()) == Metrics((ZERO,) * 8, (None,) * 8, None, 0, 0, None)


def test_every_verdict_including_review():
    rows = tuple(Sample(label, label, label) for label in LABELS)
    result = score_verdicts(rows)
    assert result.f1 == (1.0,) * 8
    assert result.macro_f1 == 1.0
    assert result.intended == 1
    assert result.false_blocks == result.false_block_rate == 0
    assert result.matrix[6] == (0, 0, 0, 0, 0, 0, 1, 0)


def test_example_and_order():
    rows = (
        Sample("A", "intended_change", "intended_change"),
        Sample("B", "intended_change", "forbidden_write"),
        Sample("C", "intended_change", "review"),
        Sample("D", "preserved", "preserved"),
    )
    result = score_verdicts(rows)
    assert result == score_verdicts(rows[::-1])
    assert result.matrix == (
        (1, 0, 0, 0, 0, 0, 0, 0),
        (0, 1, 0, 0, 0, 0, 1, 1),
        ZERO,
        ZERO,
        ZERO,
        ZERO,
        ZERO,
        ZERO,
    )
    assert result.f1 == (1.0, 0.5, None, None, None, None, 0.0, 0.0)
    assert result.macro_f1 == pytest.approx(0.375)
    assert (result.intended, result.false_blocks) == (3, 1)
    assert result.false_block_rate == pytest.approx(1 / 3)


def test_absent_classes_and_repeated_errors():
    result = score_verdicts(
        (
            Sample("v", "review", "regression"),
            Sample("V", "review", "regression"),
        )
    )
    assert result.matrix[6][3] == 2
    assert result.f1 == (None, None, None, 0.0, None, None, 0.0, None)
    assert result.macro_f1 == 0.0
    assert (result.intended, result.false_blocks, result.false_block_rate) == (0, 0, None)


@pytest.mark.parametrize(
    "label,blocks",
    [
        ("preserved", 0),
        ("intended_change", 0),
        ("missed_change", 1),
        ("regression", 1),
        ("fixed", 0),
        ("persistent", 1),
        ("review", 0),
        ("forbidden_write", 1),
    ],
)
def test_only_blocks_on_intended_changes(label, blocks):
    result = score_verdicts(
        (
            Sample("A", "intended_change", label),
            Sample("B", "fixed", "forbidden_write"),
        )
    )
    assert result.intended == 1
    assert result.false_blocks == blocks
    assert result.false_block_rate == blocks


@pytest.mark.parametrize(
    "bad",
    [
        Sample("", "review", "review"),
        Sample(" \t", "review", "review"),
        Sample(None, "review", "review"),
        Sample(" A ", "fixed", "review"),
        Sample("A", "review", "review"),
        Sample("B", "unknown", "fixed"),
        Sample("B", "fixed", " review"),
        Sample("B", "Review", "review"),
        Sample("B", None, "review"),
        Sample("B", "fixed", False),
    ],
)
def test_invalid_sample(bad):
    with pytest.raises(ValueError):
        score_verdicts((Sample("A", "review", "review"), bad))
