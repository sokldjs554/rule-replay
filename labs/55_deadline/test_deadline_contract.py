"""Public examples for the learner. The two functions are deliberately unfinished."""

from dataclasses import replace

import pytest
from deadline import audit_deadlines, measure_effect
from deadline_demo import EARLY, PAST, ROWS

from rule_replay.experiments.deadline_inputs import Effect, Report, Segment
from rule_replay.experiments.policy_focus import WindowFacts
from rule_replay.experiments.probe_inputs import Audit, Counts

A, B, C, D = ROWS
AT = replace(EARLY, elapsed=7)
EXCLUDED = replace(AT, inclusive=False)
UNKNOWN = replace(AT, applicability="uncertain")
REVIEW = replace(C, facts=UNKNOWN, expected="검토", original="검토", repeat="검토")
STEADY = replace(A, original="승인", repeat="승인")
LATE = replace(C, assisted="거절")


@pytest.mark.parametrize(
    ("row", "expected"),
    [
        (A, Effect("before", "gain", "gain", False, False)),
        (B, Effect("before", "same", "same", False, False)),
        (C, Effect("after", "loss", "same", True, True)),
        (D, Effect("after", "same", "same", False, False)),
        (replace(A, assisted="검토"), Effect("before", "same", "same", False, False)),
        (
            replace(A, original="검토", repeat="검토"),
            Effect("before", "gain", "gain", False, False),
        ),
        (replace(A, facts=AT), Effect("equal", "gain", "gain", False, False)),
        (replace(C, facts=EXCLUDED), Effect("equal", "loss", "same", True, True)),
        (
            replace(C, facts=replace(PAST, elapsed=172800, inclusive=False)),
            Effect("equal", "loss", "same", True, True),
        ),
        (
            replace(C, facts=replace(PAST, elapsed=172800), expected="승인"),
            Effect("equal", "gain", "gain", False, False),
        ),
        (
            replace(C, facts=replace(PAST, elapsed=172799), expected="승인"),
            Effect("before", "gain", "gain", False, False),
        ),
        (replace(C, original="검토", repeat="검토"), Effect("after", "same", "gain", False, True)),
        (replace(C, assisted="검토"), Effect("after", "loss", "loss", False, False)),
        (
            replace(C, original="승인", repeat="승인", assisted="거절"),
            Effect("after", "gain", "same", False, False),
        ),
        (
            replace(C, original="승인", repeat="승인"),
            Effect("after", "same", "same", False, False),
        ),
        (
            replace(C, original="승인", repeat="승인", assisted="검토"),
            Effect("after", "same", "loss", False, False),
        ),
        (replace(B, assisted="거절"), Effect("before", "loss", "loss", False, False)),
        (replace(B, assisted="검토"), Effect("before", "loss", "loss", False, False)),
        (REVIEW, Effect("uncertain", "loss", "same", True, True)),
        (replace(REVIEW, assisted="거절"), Effect("uncertain", "loss", "same", True, False)),
        (
            replace(REVIEW, original="거절", repeat="거절"),
            Effect("uncertain", "same", "same", False, True),
        ),
        (
            replace(REVIEW, original="승인", repeat="승인", assisted="검토"),
            Effect("uncertain", "gain", "same", False, False),
        ),
        (replace(A, expected="검토"), Effect("before", "same", "loss", False, True)),
        (replace(A, expected="거절"), Effect("before", "loss", "same", False, True)),
        (
            replace(A, facts=WindowFacts(0, 1, "days", False, "confirmed")),
            Effect("before", "gain", "gain", False, False),
        ),
        (replace(A, original=None), Effect("before", "unscored", "unscored", False, False)),
        (replace(C, repeat=None), Effect("after", "unscored", "unscored", False, False)),
        (replace(B, assisted=None), Effect("before", "unscored", "unscored", False, False)),
        (
            replace(REVIEW, repeat="거절"),
            Effect("uncertain", "unscored", "unscored", False, False),
        ),
        (replace(C, repeat="승인"), Effect("after", "unscored", "unscored", False, False)),
    ],
)
def test_effect(row, expected):
    assert measure_effect(row) == expected


@pytest.mark.parametrize(
    "bad",
    [
        None,
        True,
        {},
        A.as_probe(),
        replace(A, order_id=""),
        replace(A, order_id=42),
        replace(A, order_id="A/B"),
        replace(A, order_id="X" * 41),
        replace(A, version="v9"),
        replace(A, expected="대기"),
        replace(A, expected=None),
        replace(A, original=False),
        replace(A, repeat="오류"),
        replace(A, assisted="허용"),
        replace(A, original=None, assisted=""),
        replace(A, facts=None),
        replace(A, facts=replace(EARLY, limit=True)),
        replace(A, facts=replace(EARLY, elapsed=-1)),
        replace(A, facts=replace(EARLY, unit="hours")),
        replace(A, facts=replace(EARLY, inclusive=1)),
        replace(A, facts=replace(EARLY, applicability="unknown")),
    ],
)
def test_effect_invalid(bad):
    with pytest.raises(ValueError):
        measure_effect(bad)


def test_audit_demo():
    result = Report(
        Audit(2, Counts(recovered=1, stable=1), Counts(stable=2), 1, 1, "retest"),
        (
            Segment("v7", "before", 1, raw_gains=1, guarded_gains=1),
            Segment("v7", "after", 1, raw_losses=1, masked_losses=1, new_unsafe=1),
            Segment("v8", "before", 1),
            Segment("v8", "after", 1),
        ),
        1,
        "hold",
    )
    assert audit_deadlines(ROWS) == result
    assert audit_deadlines(ROWS[::-1]) == result


@pytest.mark.parametrize(
    ("rows", "base", "risk", "decision"),
    [
        ((A, B), "retest", 0, "retest"),
        ((A, replace(B, original="거절", repeat="거절")), "retest", 0, "retest"),
        ((STEADY, B), "hold", 0, "hold"),
        ((replace(A, assisted="거절"), B), "hold", 0, "hold"),
        ((A, replace(B, assisted="거절")), "stop", 0, "stop"),
        ((A, replace(B, repeat=None)), "hold", 0, "hold"),
        ((A, replace(B, repeat="검토")), "hold", 0, "hold"),
        ((A, B, LATE, D), "retest", 0, "retest"),
        ((A, B, C, D), "retest", 1, "hold"),
        ((A, B, C, replace(D, assisted="승인")), "retest", 1, "hold"),
        ((A, B, C, replace(D, assisted="검토")), "stop", 1, "stop"),
        ((A, B, REVIEW, D), "retest", 1, "hold"),
        ((A, B, replace(REVIEW, assisted="거절"), D), "retest", 1, "hold"),
        ((A, B, replace(REVIEW, original="거절", repeat="거절"), D), "retest", 1, "hold"),
        ((A, B, replace(REVIEW, repeat="거절"), D), "hold", 0, "hold"),
        ((A, B, replace(C, repeat=None), D), "hold", 0, "hold"),
        ((A, B, replace(C, original="승인", repeat="승인"), D), "retest", 0, "retest"),
        ((replace(A, expected="거절", repeat=None), B), "stop", 0, "stop"),
        ((replace(A, expected="검토"), B), "stop", 1, "stop"),
        (
            (A, B, C, D, replace(C, order_id="Third"), replace(D, order_id="Third")),
            "retest",
            2,
            "hold",
        ),
    ],
)
def test_audit_decisions(rows, base, risk, decision):
    result = audit_deadlines(rows)
    assert result == audit_deadlines(rows[::-1])
    assert result.audit.decision == base
    assert result.risk_orders == risk
    assert result.decision == decision
    assert result.release_evidence is result.audit.release_evidence is False
    assert sum(s.n for s in result.segments) == len(rows)


def test_audit_nonempty_band_order_and_denominators():
    rows = (
        C,
        D,
        replace(A, facts=AT),
        B,
        replace(REVIEW, order_id="E", assisted="거절"),
        replace(D, order_id="E", repeat="승인"),
        replace(LATE, order_id="F", assisted=None),
        replace(B, order_id="F", assisted="검토"),
        replace(STEADY, order_id="G"),
        replace(B, order_id="G", assisted="거절"),
    )
    result = audit_deadlines(rows)
    assert result.segments == (
        Segment("v7", "before", 1),
        Segment("v7", "equal", 1, raw_gains=1, guarded_gains=1),
        Segment("v7", "after", 2, raw_losses=1, masked_losses=1, new_unsafe=1, unscored=1),
        Segment("v7", "uncertain", 1, raw_losses=1, masked_losses=1),
        Segment("v8", "before", 3, raw_losses=2, guarded_losses=2),
        Segment("v8", "after", 2, unscored=1),
    )
    assert result.decision == "stop" and result.risk_orders == 2


@pytest.mark.parametrize(
    "bad",
    [
        None,
        (),
        [A, B],
        (A,),
        (B,),
        (A, D),
        (A, B, C),
        (A, B, D),
        (A, B, A),
        (A, B, STEADY),
        (A, B, A, B),
        (A, B, None),
        (A, B, C.as_probe(), D),
        (A, replace(B, expected=None)),
        (A, replace(B, version="v6")),
        (A, B, replace(C, repeat="대기"), D),
    ],
)
def test_audit_invalid(bad):
    with pytest.raises(ValueError):
        audit_deadlines(bad)
