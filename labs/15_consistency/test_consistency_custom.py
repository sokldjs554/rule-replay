from dataclasses import replace

from consistency import Consistency, Trial, analyze_consistency


def test_order_and_case_boundaries():
    rows = (
        Trial("A", 3, "승인", "pass"),
        Trial("B", 2, "거절", "pass"),
        Trial("A", 1, "승인", "pass"),
        Trial("B", 3, "거절", "pass"),
        Trial("A", 2, "승인", "pass"),
        Trial("B", 1, "거절", "pass"),
    )
    expected = Consistency(2, 2, 0, 0, 1.0, 4, 0, 0.0)
    assert analyze_consistency(("A", "B"), rows, 3) == expected
    assert analyze_consistency(("B", "A"), rows[::-1], 3) == expected


def test_same_decision_different_storage():
    rows = tuple(Trial("A", i, "승인", "pass") for i in range(1, 6))
    missing_receipt = rows[:2] + (replace(rows[2], status="fail"),) + rows[3:]

    before = analyze_consistency(("A",), rows, 5)
    after = analyze_consistency(("A",), missing_receipt, 5)
    assert before.pass_k == 1.0
    assert after.pass_k == 0.0
    assert after.failed == 1
    assert before.comparable == after.comparable == 4
    assert before.flip_rate == after.flip_rate == 0.0
