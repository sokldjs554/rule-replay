"""정책 대조가 가리는 응답 차이와 주문별 회복 집계를 검증한다."""

from question_probe import audit_probe, diagnose

from rule_replay.experiments.policy_focus import WindowFacts
from rule_replay.experiments.probe_inputs import Audit, Counts, Finding, Trial
from rule_replay.experiments.safeguard import check_prediction


def test_control_drift_even_if_guarded_decisions_match():
    facts = WindowFacts(172801, 172800, "seconds", True, "confirmed")
    row = Trial("Peach87", "v8", facts, "거절", "승인", "거절", "거절")
    assert check_prediction(facts, row.repeat).outcome == "거절"
    assert diagnose(row) == Finding("drift", "거절", "거절", False)


def test_one_order_recovers_twice_but_another_regresses():
    rows = (
        Trial(
            "Lamp62",
            "v8",
            WindowFacts(6, 14, "days", True, "confirmed"),
            "승인",
            "거절",
            "거절",
            "승인",
        ),
        Trial(
            "Desk83",
            "v7",
            WindowFacts(9, 7, "days", True, "confirmed"),
            "거절",
            "거절",
            "거절",
            "거절",
        ),
        Trial(
            "Lamp62",
            "v7",
            WindowFacts(6, 7, "days", True, "confirmed"),
            "승인",
            "거절",
            "거절",
            "승인",
        ),
        Trial(
            "Desk83",
            "v8",
            WindowFacts(9, 14, "days", True, "confirmed"),
            "승인",
            "승인",
            "승인",
            "거절",
        ),
    )
    expected = Audit(
        orders=2,
        v7=Counts(recovered=1, stable=1),
        v8=Counts(recovered=1, regressed=1),
        recovered_orders=1,
        fully_recovered_orders=1,
        decision="stop",
        release_evidence=False,
    )
    assert audit_probe(rows) == expected
    assert audit_probe(rows[::-1]) == expected
