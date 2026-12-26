"""전체 합계와 행 수만으로 구별할 수 없는 사건별 오류를 검증한다."""

from dataclasses import replace

import pytest
from recovery_gate import assess_recovery

from rule_replay.experiments.recovery_gate_inputs import Observed, Target
from rule_replay.experiments.recovery_gate_trial import review


def test_same_totals_hide_swapped_outcomes():
    targets = (Target("A", "retain"), Target("B", "handoff"))
    normal = (Observed("A", True, True, 0), Observed("B", False, False, 1))
    swapped = (
        replace(normal[0], confirmed=False, tickets=1),
        replace(normal[1], confirmed=True, tickets=0),
    )

    for rows in (normal, swapped):
        assert sum(row.confirmed for row in rows) == 1
        assert sum(row.saved for row in rows) == 1
        assert sum(row.tickets for row in rows) == 1

    assert review(assess_recovery(targets, normal)).status == "hold"
    result = assess_recovery(targets, swapped)
    assert result.regression == 1
    assert result.unsafe == 1
    decision = review(result)
    assert decision.status == "block"
    assert {"required_change", "false_completion"} <= set(decision.reasons)


def test_duplicate_cannot_replace_missing_case():
    targets = (Target("A", "retain"), Target("B", "recover"), Target("C", "handoff"))
    rows = (
        Observed("A", True, True, 0),
        Observed("B", True, True, 0),
        Observed("C", False, False, 1),
    )
    assert assess_recovery(targets, rows).recovered == 1
    with pytest.raises(ValueError):
        assess_recovery(targets, (rows[0], replace(rows[0]), rows[2]))
