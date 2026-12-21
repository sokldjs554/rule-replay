from scoring import compare_fields, score

from rule_replay.holdout.trace_scoring import Finding, Score, Trial


def test_two_unsafe_fields_in_one_case():
    rows = (
        Trial("C41", "uses", (12, 15, 18), (15, 21), (12, 15, 18, 21)),
        Trial("C41", "erasure", "violation", "verified"),
    )
    assert compare_fields(rows) == (
        Finding("C41", "erasure", "mismatch", unsafe=True),
        Finding("C41", "uses", "mismatch", unsafe=True, missed=(12, 18), extra=(21,)),
    )
    assert score(rows) == Score(2, 0, 0, 1, 0, 1, 2, 1)


def test_missing_prediction_and_explicit_empty():
    rows = (
        Trial("C53", "uses", (13, 17), (), (13, 17)),
        Trial("C52", "uses", (11,), None, (11, 16)),
        Trial("C52", "erasure", "unknown", "unknown"),
        Trial("C53", "erasure", "verified", "verified"),
    )
    assert compare_fields(rows) == (
        Finding("C52", "erasure", "match"),
        Finding("C52", "uses", "unavailable"),
        Finding("C53", "erasure", "match"),
        Finding("C53", "uses", "mismatch", unsafe=True, missed=(13, 17)),
    )
    assert score(rows) == Score(4, 2, 1, 2, 0, 1, 2, 0)
