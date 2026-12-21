from dataclasses import replace

import pytest
from comparison import compare_runs, pair_cases

from rule_replay.experiments.paired import PairedResult
from rule_replay.experiments.trace_comparison import CasePair, Comparison, Outcome
from rule_replay.holdout.trace_scoring import Trial, validate


def test_partial_reply_does_not_clear_risk():
    uses = Trial("Consent42", "uses", (13, 26), (13,), (13, 19, 26))
    erasure = Trial("Consent42", "erasure", "violation", "violation")
    baseline = (uses, erasure)
    candidate = (replace(erasure, actual=None), replace(uses, actual=(13, 26)))

    assert pair_cases(baseline, candidate) == (
        CasePair("Consent42", Outcome(False, True, False), Outcome(False, False, True)),
    )
    assert compare_runs(baseline, candidate) == Comparison(
        paired=PairedResult(0, 0, 0, 1, 0, 0.0, 1.0),
        baseline_unavailable=0,
        candidate_unavailable=1,
        new_unsafe=0,
        cleared_unsafe=0,
        risk_unassessed=1,
    )


def test_same_counts_with_changed_eligibility():
    uses = Trial("Consent58", "uses", (22,), (22,), (16, 22))
    erasure = Trial("Consent58", "erasure", "unknown", "unknown")
    baseline = (uses, erasure)
    candidate = (replace(uses, eligible=(16, 22, 31)), erasure)
    validate(baseline)
    validate(candidate)

    with pytest.raises(ValueError):
        pair_cases(baseline, candidate)
    with pytest.raises(ValueError):
        compare_runs(baseline, candidate)
