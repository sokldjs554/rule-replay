"""경계 포함 여부와 판본 간 중복 위험을 검증한다."""

from dataclasses import replace

from deadline import audit_deadlines, measure_effect

from rule_replay.experiments.deadline_inputs import Effect, Observation, Report, Segment
from rule_replay.experiments.policy_focus import WindowFacts
from rule_replay.experiments.probe_inputs import Audit, Counts


def test_equal_limit_with_different_boundary_rules():
    facts = WindowFacts(72 * 3600, 72 * 3600, "seconds", True, "confirmed")
    included = Observation("Lime63", "v7", facts, "승인", "거절", "거절", "승인")
    excluded = replace(
        included, version="v8", facts=replace(facts, inclusive=False), expected="거절"
    )

    assert measure_effect(included) == Effect("equal", "gain", "gain", False, False)
    assert measure_effect(excluded) == Effect("equal", "loss", "same", True, True)


def test_distinct_orders_with_overlapping_risks():
    late = Observation(
        "Tray81",
        "v7",
        WindowFacts(19, 7, "days", True, "confirmed"),
        "거절",
        "거절",
        "거절",
        "승인",
    )
    early = Observation(
        "Cup94", "v7", WindowFacts(4, 7, "days", True, "confirmed"), "승인", "거절", "거절", "승인"
    )
    rows = (
        replace(late, version="v8", facts=replace(late.facts, limit=14)),
        early,
        late,
        replace(
            early,
            version="v8",
            facts=replace(early.facts, limit=14),
            original="승인",
            repeat="승인",
        ),
    )
    expected = Report(
        audit=Audit(2, Counts(stable=1, recovered=1), Counts(stable=2), 1, 1, "retest"),
        segments=(
            Segment("v7", "before", 1, raw_gains=1, guarded_gains=1),
            Segment("v7", "after", 1, raw_losses=1, masked_losses=1, new_unsafe=1),
            Segment("v8", "before", 1),
            Segment("v8", "after", 1, raw_losses=1, masked_losses=1, new_unsafe=1),
        ),
        risk_orders=1,
        decision="hold",
        release_evidence=False,
    )
    assert audit_deadlines(rows) == expected
    assert audit_deadlines(rows[::-1]) == expected
