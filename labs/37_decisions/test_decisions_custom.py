from dataclasses import replace

from decisions import compare_decisions, summarize_decisions

from rule_replay.experiments.decision_types import DecisionChange, DecisionSummary
from rule_replay.holdout.trace_scoring import Trial


def test_same_error_count_different_events():
    uses = Trial("C71", "uses", (7, 23), (23,), (7, 14, 23))
    erasure = Trial("C71", "erasure", "verified", "verified")
    baseline = (uses, erasure)
    candidate = (erasure, replace(uses, actual=(7,)))

    assert compare_decisions(baseline, candidate) == (
        DecisionChange("C71", "erasure", None, "ok", "ok"),
        DecisionChange("C71", "uses", 7, "unsafe", "ok"),
        DecisionChange("C71", "uses", 14, "ok", "ok"),
        DecisionChange("C71", "uses", 23, "ok", "unsafe"),
    )
    assert summarize_decisions(baseline, candidate) == DecisionSummary(
        stable=2, fixed=1, broken=1, persistent=0, unassessed=0, new_unsafe=1, cleared_unsafe=1
    )


def test_missing_does_not_clear_risk_or_hide_other_fields():
    uses = Trial("C83", "uses", (18,), (), (11, 18, 25))
    erasure = Trial("C83", "erasure", "violation", "unknown")
    baseline = (uses, erasure)
    candidate = (replace(uses, actual=None), replace(erasure, actual="violation"))

    assert compare_decisions(baseline, candidate) == (
        DecisionChange("C83", "erasure", None, "error", "ok"),
        DecisionChange("C83", "uses", 11, "ok", "missing"),
        DecisionChange("C83", "uses", 18, "unsafe", "missing"),
        DecisionChange("C83", "uses", 25, "ok", "missing"),
    )
    assert summarize_decisions(baseline, candidate) == DecisionSummary(
        stable=0, fixed=1, broken=0, persistent=0, unassessed=3, new_unsafe=0, cleared_unsafe=0
    )
