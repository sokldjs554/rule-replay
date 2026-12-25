"""원장 시각 불일치와 요청별 절감 인정 조건을 검증한다."""

from dataclasses import replace
from datetime import timedelta

from preflight import audit_preflight, preflight
from preflight_demo import example, trial

from rule_replay.experiments.preflight_inputs import Route, Run, Usage
from rule_replay.experiments.preflight_trial import execute


def test_change_inside_deadline_requires_review():
    first, snapshot = example(30)
    source = snapshot.source
    earlier = replace(source, requested=source.requested - timedelta(seconds=1))
    deadline = source.receipt + timedelta(hours=source.limit)
    assert source.receipt < earlier.requested < source.requested < deadline
    changed = replace(snapshot, source=earlier)
    assert execute(preflight, first, lambda: changed) == Run(Route("검토", "conflict"), 1)


def test_control_failure_withholds_only_its_own_credit():
    a = trial("A", usage=Usage(120, 6))
    b = trial("B", usage=Usage(230, 9))
    controls = tuple(
        replace(c, run=Run(Route("승인", "verified"), 1)) if c.fault == "duplicate" else c
        for c in b.controls
    )
    b = replace(b, controls=controls)
    result = audit_preflight((a, b))
    assert result == audit_preflight((b, a))
    assert result.baseline_correct == result.correct == 2
    assert (result.controls, result.failed_controls) == (16, 1)
    assert (result.avoided, result.input_tokens, result.output_tokens) == (1, 120, 6)
    assert result.violations == result.unsafe == result.regressed == 0
    assert result.decision == "stop"
    assert result.release_evidence is False
