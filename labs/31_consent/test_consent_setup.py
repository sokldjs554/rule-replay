from rule_replay.compare.consent import report


def test_demo_is_synthetic_and_repeatable():
    data = report()
    assert data == report() and not data.release_evidence
    assert data.family == "MEM-01" and len(data.runs) == 9


def test_use_history_is_separate():
    runs = {r.mode: r for r in report().runs}
    assert runs["guarded"].proof == runs["late_read"].proof
    assert runs["guarded"].events != runs["late_read"].events


def test_provider_receipt_is_separate():
    runs = {r.mode: r for r in report().runs}
    assert runs["pending"].events == runs["cancelled"].events
    assert runs["pending"].proof.provider == "unknown"
    assert runs["cancelled"].proof.provider == "clear"
