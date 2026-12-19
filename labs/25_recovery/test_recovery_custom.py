from recovery_stats import TARGET_US, Observation, summarize


def test_after_detection_uses_matched_trials():
    rows = tuple(
        Observation(
            fault="crash",
            number=number,
            detected_us=detected,
            checked_us=checked,
            tickets=1,
            results=1,
            state="completed",
        )
        for number, detected, checked in ((1, 90, 100), (2, 10, 120))
    )
    stats = summarize(rows)
    assert stats.detection_p95_us == 90
    assert stats.recovery_p95_us == 120
    assert stats.after_detection_p95_us == 110
    assert stats.after_detection_p95_us != stats.recovery_p95_us - stats.detection_p95_us


def test_a_fast_duplicate_cannot_pass():
    rows = tuple(
        Observation(
            fault="duplicate",
            number=number,
            detected_us=100_000,
            checked_us=500_000,
            tickets=2 if number == 17 else 1,
            results=1,
            state="completed",
        )
        for number in range(1, 31)
    )
    stats = summarize(rows)
    assert stats.trials == 30
    assert stats.verified == 29
    assert stats.duplicate_effects == 1
    assert stats.recovery_p95_us == 500_000 < TARGET_US
    assert stats.meets_target is False
