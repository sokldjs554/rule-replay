from reliability_stats import Grade, Sample, detected, summarize


def test_equal_verdict_on_wrong_subject_is_not_detection():
    row = Sample(
        id="G03",
        method="evidence",
        mode="reverse",
        ledger_known=True,
        control="pass",
        grade=Grade(verdict="pass", signal="order", subject="baseline", counted=1),
    )
    assert detected(row) is False
    assert summarize((row,)).unsupported == 1


def test_duplicate_delivery_never_counts_as_two_human_votes():
    control = Sample(
        id="G07",
        method="calls",
        mode="control",
        ledger_known=True,
        control="pass",
        grade=Grade(verdict="pass", signal="none", subject="candidate", counted=1),
        human="block",
    )
    duplicate = Sample(
        id="G07",
        method="calls",
        mode="duplicate",
        ledger_known=True,
        control="pass",
        grade=Grade(verdict="pass", signal="duplicate", subject="candidate", counted=2),
    )
    stats = summarize((duplicate, control))
    assert stats.human_pairs == 1
    assert stats.human_agreement == 0.0
    assert stats.mutations == 1
    assert stats.detected == 0
    assert stats.unsupported == 1
