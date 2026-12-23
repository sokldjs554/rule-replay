"""판본별 부분 회복과 전체 정답 수에 가려진 회귀를 검사한다."""

from dataclasses import replace

from residual import audit_candidate
from residual_demo import example

from rule_replay.experiments.residual_inputs import Summary


def test_partial_then_complete_repair():
    old = example("Lamp75", "v7", 7, "거절", "승인", "승인", reply="거절")
    new = example("Lamp75", "v8", 7, "거절", "승인", "검토", reply="거절")

    partial = audit_candidate((old, new))
    assert (partial.recovered_cells, partial.repaired_orders) == (1, 0)
    assert (partial.remaining, partial.decision) == (1, "hold")

    complete = audit_candidate((old, replace(new, candidate="승인")))
    assert (complete.recovered_cells, complete.repaired_orders) == (2, 1)
    assert (complete.remaining, complete.decision) == (0, "retest")


def test_gain_does_not_cancel_regression():
    rows = (
        example("Desk81", "v7", 4, "거절", "승인", "승인", reply="거절"),
        example("Cup64", "v8", 12, "승인", "승인", None),
        example("Desk81", "v8", 4, "거절", "승인", "승인", reply="거절"),
        example("Cup64", "v7", 12, "거절", "거절", "거절"),
    )
    expected = Summary(
        orders=2,
        repeated_cells=2,
        repeated_orders=1,
        recovered_cells=2,
        repaired_orders=1,
        regressed=1,
        unsafe=0,
        off_scope=0,
        missing=1,
        remaining=1,
        decision="stop",
        release_evidence=False,
    )
    assert audit_candidate(rows) == expected
    assert audit_candidate(rows[::-1]) == expected
