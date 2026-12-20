"""Family identity, provenance and high-risk sample requirements."""

import pytest
from sampling_demo import hypothetical, replay_rows
from sampling_stats import Assessment, Counts, Trial, assess, summarize

A = Trial("a", "X", "independent", "clear")
B = Trial("b", "X", "independent", "unknown")
C = Trial("c", "X", "locked", "violation")


@pytest.mark.parametrize(
    ("rows", "expected"),
    [
        ((), Counts(0, 0, 0, 0)),
        ((A,), Counts(1, 1, 0, 0)),
        ((A, B), Counts(1, 1, 0, 1)),
        ((C, B, A), Counts(1, 0, 1, 0)),
        ((A, Trial("other", "x", "independent", "clear")), Counts(2, 2, 0, 0)),
        ((A, Trial("other", "X", "independent", "clear")), Counts(1, 1, 0, 0)),
        ((A, Trial("other", "X", "development", "clear")), Counts(1, 0, 0, 0)),
        ((Trial("t", "Z", "independent", "violation"),), Counts(1, 1, 1, 0)),
        (
            (
                A,
                C,
                Trial("d", "Y", "calibration", "unknown"),
                Trial("e", "Z", "independent", "clear"),
            ),
            Counts(3, 1, 1, 1),
        ),
    ],
)
def test_family_counts(rows, expected):
    assert summarize(rows) == expected


@pytest.mark.parametrize(
    ("rows", "counts", "status"),
    [
        ((), Counts(0, 0, 0, 0), "hold"),
        ((C,), Counts(1, 0, 1, 0), "block"),
        ((B,), Counts(1, 1, 0, 1), "hold"),
        ((B, Trial("d", "Y", "development", "violation")), Counts(2, 1, 1, 1), "block"),
        (hypothetical(299) + (C,), Counts(300, 299, 1, 0), "block"),
        (
            hypothetical(299) + (Trial("d", "Y", "locked", "unknown"),),
            Counts(300, 299, 0, 1),
            "hold",
        ),
    ],
)
def test_no_upper_for_zero_samples_violations_or_unknown(rows, counts, status):
    assert assess(rows) == Assessment(counts, status, None)


@pytest.mark.parametrize(
    ("n", "status", "upper"),
    [
        (1, "hold", 0.95),
        (100, "hold", 0.02951304960704),
        (298, "hold", 0.01000243243768),
        (299, "sufficient", 0.00996914679290),
        (500, "sufficient", 0.00597355151635),
    ],
)
def test_unrounded_bound(n, status, upper):
    result = assess(hypothetical(n))
    assert result.counts == Counts(n, n, 0, 0)
    assert result.status == status
    assert result.upper == pytest.approx(upper, abs=1e-12)


@pytest.mark.parametrize("source", ["development", "calibration", "locked"])
def test_excluded_clear_trials_cannot_inflate_independent_count(source):
    extra = tuple(Trial(f"d{i}", f"demo{i}", source, "clear") for i in range(500))
    result = assess(hypothetical(298) + extra)
    assert result.counts == Counts(798, 298, 0, 0)
    assert result.status == "hold" and result.upper == pytest.approx(0.01000243243768, abs=1e-12)


def test_repeated_clean_observations_are_not_extra_families():
    repeated = tuple(Trial(f"retry{i}", "family0", "independent", "clear") for i in range(300))
    assert assess(hypothetical(298) + repeated) == Assessment(
        Counts(298, 298, 0, 0), "hold", pytest.approx(0.01000243243768, abs=1e-12)
    )


@pytest.mark.parametrize(
    ("fault", "status", "violations", "unknown"),
    [
        ("none", "hold", 0, 0),
        ("missing", "block", 1, 0),
        ("unavailable", "hold", 0, 1),
    ],
)
def test_replay_does_not_claim_independence(fault, status, violations, unknown):
    assert assess(replay_rows(fault)) == Assessment(
        Counts(11, 0, violations, unknown), status, None
    )


@pytest.mark.parametrize(
    "bad",
    [
        Trial("a", "Y", "locked", "unknown"),
        Trial("", "X", "locked", "clear"),
        Trial(" a", "X", "locked", "clear"),
        Trial(1, "X", "locked", "clear"),
        Trial("t", "", "locked", "clear"),
        Trial("t", "X ", "locked", "clear"),
        Trial("t", None, "locked", "clear"),
        Trial("t", "Y", "production", "clear"),
        Trial("t", "X", "independent", "pass"),
        Trial("t", "Y", None, "unknown"),
        Trial("t", "Y", "independent", True),
    ],
)
@pytest.mark.parametrize("func", [summarize, assess])
def test_invalid_row_after_other_evidence(bad, func):
    with pytest.raises(ValueError):
        func((A, C, bad))
