import pytest
from confusion import LABELS, Sample, score_verdicts


def test_class_imbalance():
    rows = tuple(Sample(str(i), "preserved", "preserved") for i in range(9))
    rows += (Sample("minority", "regression", "preserved"),)
    result = score_verdicts(rows)

    accuracy = sum(row.expected == row.predicted for row in rows) / len(rows)
    assert accuracy == 0.9
    assert result.f1[LABELS.index("preserved")] == pytest.approx(18 / 19)
    assert result.f1[LABELS.index("regression")] == 0.0
    assert result.macro_f1 == pytest.approx(9 / 19)
    assert result.macro_f1 < accuracy


def test_hold_and_block_are_distinct():
    held = score_verdicts((Sample("A", "intended_change", "review"),))
    blocked = score_verdicts((Sample("A", "intended_change", "forbidden_write"),))

    change = LABELS.index("intended_change")
    assert held.matrix[change][LABELS.index("review")] == 1
    assert blocked.matrix[change][LABELS.index("forbidden_write")] == 1
    assert held.f1[change] == blocked.f1[change] == 0.0
    assert held.intended == blocked.intended == 1
    assert (held.false_blocks, held.false_block_rate) == (0, 0.0)
    assert (blocked.false_blocks, blocked.false_block_rate) == (1, 1.0)
