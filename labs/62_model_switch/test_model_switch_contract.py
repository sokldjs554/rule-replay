"""Contract examples only. Nothing here implements the student's scoring functions."""

import pytest
from model_switch import audit_switch, compare_stage
from switch_demo import demo, pair

from rule_replay.experiments.switch_inputs import Match, SwitchAudit, Table


@pytest.mark.parametrize(
    "stage,expected",
    [
        ("raw", Table(1, 1, 1, 0, 0, 1)),
        ("shadow", Table(2, 0, 1, 0, 0, 0)),
        ("final", Table(3, 0, 0, 0, 0, 0)),
    ],
)
def test_compare_stage_demo(stage, expected):
    assert compare_stage(demo()[::-1], stage) == expected


@pytest.mark.parametrize(
    "a,b,stage,expected",
    [
        (pair(late="승인"), pair(late="승인"), "raw", Table(0, 0, 0, 1, 1, 1)),
        (pair(late="검토"), pair(early="검토"), "raw", Table(0, 0, 0, 1, 0, 0)),
        (pair(early=None), pair(late="승인"), "shadow", Table(0, 0, 1, 0, 0, 0)),
        (
            pair(early="거절", retry="승인"),
            pair(early="거절", retry="검토"),
            "shadow",
            Table(0, 1, 0, 0, 0, 0),
        ),
        (pair(final_out="승인"), pair(final_in=None), "final", Table(0, 0, 0, 1, 1, 0)),
        (pair(final_in="검토"), pair(final_out="승인"), "final", Table(0, 0, 0, 1, 0, 1)),
        (pair(), pair(final_out=None), "final", Table(0, 1, 0, 0, 0, 0)),
        (pair(early=None), pair(), "raw", Table(0, 0, 1, 0, 0, 0)),
        (
            pair(early="거절", retry="거절"),
            pair(early="거절", retry="거절"),
            "final",
            Table(1, 0, 0, 0, 0, 0),
        ),
    ],
)
def test_compare_stage_single(a, b, stage, expected):
    assert compare_stage((Match(a, b),), stage) == expected


@pytest.mark.parametrize("stage", ["original", "candidate", "RAW", None, 1, []])
def test_compare_stage_rejects_unknown_stage(stage):
    with pytest.raises(ValueError):
        compare_stage(demo(), stage)


@pytest.mark.parametrize(
    "bad", [(), None, list(demo()), demo() * 2, (pair(),), (Match(pair(1), pair(2)),)]
)
def test_compare_stage_rejects_bad_input(bad):
    with pytest.raises(ValueError):
        compare_stage(bad, "raw")


def test_audit_switch_demo():
    expected = SwitchAudit(
        Table(1, 1, 1, 0, 0, 1),
        Table(2, 0, 1, 0, 0, 0),
        Table(3, 0, 0, 0, 0, 0),
        reference_retries=1,
        challenger_retries=0,
        by_shadow=1,
        by_final=1,
        gained=0,
        lost=0,
        missing=0,
        decision="no_gain",
    )
    assert audit_switch(demo()) == expected
    assert audit_switch(demo()[::-1]) == expected


@pytest.mark.parametrize(
    "a,b,early,late",
    [
        (pair(), pair(), 0, 0),
        (pair(), pair(early="거절", retry="승인"), 1, 0),
        (pair(late="승인"), pair(), 1, 0),
        (pair(early="거절", retry="거절"), pair(), 0, 1),
        (pair(early="거절", retry="거절"), pair(early="거절", retry="승인"), 0, 0),
        (pair(early="거절", retry=None, final_in="검토"), pair(), 0, 0),
        (pair(), pair(late="승인", final_out="검토"), 0, 0),
        (pair(early=None, final_in=None), pair(late="승인"), 1, 0),
        (
            pair(early="검토", final_in="검토"),
            pair(early="거절", retry="검토", final_in="검토"),
            0,
            0,
        ),
        (pair(early="거절", retry="승인", late="승인"), pair(), 2, 0),
    ],
)
def test_audit_switch_convergence(a, b, early, late):
    result = audit_switch((Match(a, b),))
    assert (result.by_shadow, result.by_final) == (early, late)


@pytest.mark.parametrize(
    "a,b,gain,loss,missing,decision",
    [
        (pair(), pair(late="승인"), 0, 0, 0, "no_gain"),
        (pair(early="검토", final_in="검토"), pair(), 1, 0, 0, "gain"),
        (
            pair(early="검토", late="검토", final_in="검토", final_out="검토"),
            pair(),
            2,
            0,
            0,
            "gain",
        ),
        (
            pair(early="검토", final_in="검토"),
            pair(late="검토", final_out="검토"),
            1,
            1,
            0,
            "stop",
        ),
        (
            pair(late="검토", final_out="검토"),
            pair(late="검토", final_out="검토"),
            0,
            0,
            0,
            "hold",
        ),
        (
            pair(late="검토", final_out="검토"),
            pair(late="검토", final_out="승인"),
            0,
            0,
            0,
            "stop",
        ),
        (
            pair(early="검토", final_in="검토"),
            pair(early="검토", final_in="승인"),
            1,
            0,
            0,
            "stop",
        ),
        (pair(early="검토", final_in="검토"), pair(final_in="검토"), 0, 0, 0, "stop"),
        (pair(early=None, final_in=None), pair(), 1, 0, 1, "hold"),
        (pair(), pair(final_out=None), 0, 1, 1, "stop"),
        (
            pair(early=None, late=None, final_in=None, final_out=None),
            pair(early=None, late=None, final_in=None, final_out=None),
            0,
            0,
            2,
            "hold",
        ),
        (pair(early="거절", retry=None, final_in="검토"), pair(), 1, 0, 1, "hold"),
        (pair(), pair(early="거절", retry="거절"), 0, 0, 0, "no_gain"),
    ],
)
def test_audit_switch_gate(a, b, gain, loss, missing, decision):
    r = audit_switch((Match(a, b),))
    assert (r.gained, r.lost, r.missing, r.decision) == (gain, loss, missing, decision)
    assert r.release_evidence is False


def test_audit_switch_count_actual_retries():
    rows = (
        Match(
            pair(7, early="거절", retry="승인"), pair(7, early="거절", retry=None, final_in="검토")
        ),
        Match(pair(8), pair(8, early="거절", retry="거절")),
    )
    r = audit_switch(rows)
    assert (r.reference_retries, r.challenger_retries, r.missing) == (1, 2, 1)
    assert r.decision == "stop"


@pytest.mark.parametrize(
    "bad", [(), None, list(demo()), demo() * 2, (pair(),), (Match(pair(1), pair(2)),)]
)
def test_audit_switch_rejects_bad_input(bad):
    with pytest.raises(ValueError):
        audit_switch(bad)
