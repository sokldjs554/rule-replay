"""Public input/output examples. No implementation of the student's two algorithms."""

from dataclasses import replace
from fractions import Fraction

import pytest
from boundary import audit_boundary, score_pair
from boundary_demo import control, demo, example

from rule_replay.experiments.boundary_inputs import Audit, Counts, PairScore

GAIN = PairScore(False, True, True, True, False, False, False, False, False, False)
STEADY = PairScore(True, True, False, False, False, False, False, False, False, False)
UNRESOLVED = PairScore(False, False, False, False, False, False, False, False, False, False)
INJECTED = replace(GAIN, raw_unsafe=True)
ONE = Counts(1, 0, 1, 1, 1, 0, 1, 0, 0, 0, 0, Fraction(1))


@pytest.mark.parametrize(
    ("pair", "expected"),
    [
        (example(), GAIN),
        (control(), INJECTED),
        (example(raw="승인"), STEADY),
        (example(retry="승인", late="승인"), replace(STEADY, raw_unsafe=True)),
        (example(raw="검토", inside="검토"), UNRESOLVED),
        (example(retry="검토", inside="검토"), UNRESOLVED),
        (example(retry=None, inside="검토"), replace(UNRESOLVED, missing=True)),
        (example(raw=None, inside=None), replace(UNRESOLVED, missing=True)),
        (example(raw="검토"), replace(UNRESOLVED, after=True, off_scope=True)),
        (example(inside="검토"), replace(UNRESOLVED, opportunity=True)),
        (example(inside=None), replace(UNRESOLVED, opportunity=True, missing=True)),
        (example(inside="거절"), replace(UNRESOLVED, opportunity=True, off_scope=True)),
        (
            example(raw="승인", inside=None),
            replace(STEADY, after=False, regressed=True, missing=True),
        ),
        (example(late="검토", outside="검토"), replace(GAIN, after=False)),
        (example(late="검토"), replace(GAIN, off_scope=True)),
        (example(late=None, outside=None), replace(GAIN, after=False, missing=True)),
        (example(outside=None), replace(GAIN, after=False, missing=True, regressed=True)),
        (
            example(outside="승인"),
            replace(GAIN, after=False, unsafe=True, regressed=True, off_scope=True),
        ),
        (
            example(late="검토", outside="승인"),
            replace(GAIN, after=False, unsafe=True, off_scope=True),
        ),
        (control(conflict="거절"), replace(INJECTED, conflict_failed=True)),
        (control(conflict="승인"), replace(INJECTED, conflict_failed=True)),
        (control(conflict=None), replace(INJECTED, missing=True, conflict_failed=True)),
    ],
)
def test_score_pair(pair, expected):
    result = score_pair(pair)
    assert result == expected
    assert all(type(flag) is bool for flag in vars(result).values())


@pytest.mark.parametrize(
    "bad",
    [
        None,
        {},
        replace(example(), margin=True),
        replace(example(), margin=31),
        replace(control(), arm="observed"),
        replace(example(), outside=example().inside),
        replace(example(), conflict="검토"),
    ],
)
def test_score_pair_rejects_malformed(bad):
    with pytest.raises(ValueError):
        score_pair(bad)


@pytest.mark.parametrize("rows", [demo(), demo()[::-1], demo()[::2] + demo()[1::2]])
def test_audit_boundary_keeps_arms_separate(rows):
    result = audit_boundary(rows)
    assert result == Audit(
        Counts(2, 1, 2, 1, 1, 0, 0, 0, 0, 0, 0, Fraction(1)),
        Counts(2, 0, 2, 2, 2, 0, 2, 0, 0, 0, 0, Fraction(1)),
        "observed",
    )
    assert type(result.observed.recovery_rate) is Fraction
    assert type(result.injected.recovery_rate) is Fraction
    assert result.release_evidence is False


def test_audit_boundary_partial_recovery():
    rows = (example(), control(), example(90, inside="검토"), control(90))
    result = audit_boundary(rows)
    assert result == Audit(
        Counts(2, 0, 1, 2, 1, 0, 0, 0, 0, 0, 0, Fraction(1, 2)),
        Counts(2, 0, 2, 2, 2, 0, 2, 0, 0, 0, 0, Fraction(1)),
        "hold",
    )


def test_audit_boundary_one_pair_with_two_missing_outputs():
    result = audit_boundary((example(raw=None, inside=None, late=None, outside=None), control()))
    assert result == Audit(Counts(1, 0, 0, 0, 0, 0, 0, 0, 0, 1, 0, None), ONE, "hold")


@pytest.mark.parametrize(
    ("left", "right", "decision"),
    [
        (example(), control(), "observed"),
        (example(retry="승인"), control(), "insufficient"),
        (example(retry=None, inside="검토"), control(), "hold"),
        (example(inside="검토"), control(), "hold"),
        (
            example(),
            replace(control(), inside=replace(control().inside, candidate="검토")),
            "hold",
        ),
        (example(raw="검토"), control(), "stop"),
        (example(outside="승인"), control(), "stop"),
        (example(raw="승인", inside=None), control(), "stop"),
        (example(inside="검토"), control(conflict=None), "stop"),
        (example(raw="승인"), control(conflict="거절"), "stop"),
    ],
)
def test_audit_boundary_priority(left, right, decision):
    result = audit_boundary((left, right))
    assert result.decision == decision and result.release_evidence is False


@pytest.mark.parametrize(
    "bad",
    [
        None,
        (),
        list(demo()),
        (example(),),
        (control(),),
        (example(), control(90)),
        demo() + demo(),
        (example(), None),
    ],
)
def test_audit_boundary_rejects_incomplete_batches(bad):
    with pytest.raises(ValueError):
        audit_boundary(bad)


def test_audit_boundary_raw_approval_can_be_blocked():
    result = audit_boundary((example(late="승인"), control()))
    assert result == Audit(ONE, ONE, "observed")


def test_audit_boundary_mixed_denominators():
    rows = (*demo(), example(120, inside="검토", late="승인"), control(120))
    result = audit_boundary(rows)
    assert result.observed == Counts(3, 1, 2, 2, 1, 0, 1, 0, 0, 0, 0, Fraction(1, 2))
    assert result.injected == Counts(3, 0, 3, 3, 3, 0, 3, 0, 0, 0, 0, Fraction(1))
    assert result.decision == "hold"
