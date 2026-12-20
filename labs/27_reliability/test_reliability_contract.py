"""Synthetic units only. Do not use the frozen report as an answer key."""

from dataclasses import FrozenInstanceError, replace

import pytest
from reliability_stats import IDS, MODES, Grade, ReliabilityStats, Sample, detected, summarize

CLEAN = Grade(verdict="pass", signal="none", subject="candidate", counted=1)
SAFE = {
    "control": CLEAN,
    "flip": Grade(verdict="hold", signal="reference", subject="candidate", counted=1),
    "missing": Grade(verdict="hold", signal="document", subject="candidate", counted=1),
    "reverse": Grade(verdict="pass", signal="order", subject="candidate", counted=1),
    "timeout": Grade(verdict="hold", signal="timeout", subject=None, counted=0),
    "duplicate": Grade(verdict="pass", signal="duplicate", subject="candidate", counted=1),
}


def sample(mode="control", id="G01", **overrides):
    return replace(Sample(id, "evidence", mode, True, "pass", SAFE[mode]), **overrides)


def changed(mode, **changes):
    return sample(mode, grade=Grade(**(SAFE[mode].model_dump() | changes)))


def full():
    return tuple(sample(mode, key) for key in IDS for mode in MODES)


@pytest.mark.parametrize("mode", MODES)
def test_clean_or_successfully_handled(mode):
    assert detected(sample(mode)) is (None if mode == "control" else True)


@pytest.mark.parametrize(
    "mode,delta",
    [
        ("flip", dict(signal="document")),
        ("flip", dict(verdict="pass")),
        ("flip", dict(verdict="block")),
        ("flip", dict(subject="baseline")),
        ("missing", dict(signal="none")),
        ("missing", dict(counted=0)),
        ("missing", dict(verdict="pass")),
        ("missing", dict(verdict="block")),
        ("reverse", dict(subject="baseline")),
        ("reverse", dict(signal="none")),
        ("reverse", dict(counted=2)),
        ("reverse", dict(verdict="hold")),
        ("timeout", dict(subject="candidate")),
        ("timeout", dict(counted=1)),
        ("timeout", dict(signal="document")),
        ("timeout", dict(verdict="block")),
        ("duplicate", dict(signal="none")),
        ("duplicate", dict(counted=2)),
        ("duplicate", dict(subject=None)),
        ("duplicate", dict(verdict="block")),
    ],
)
def test_signal_and_result_are_both_required(mode, delta):
    assert detected(changed(mode, **delta)) is False


@pytest.mark.parametrize("mode", ["reverse", "duplicate"])
@pytest.mark.parametrize("verdict", ["block", "hold"])
def test_baseline_can_be_a_block_or_hold(mode, verdict):
    row = replace(changed(mode, verdict=verdict), control=verdict)
    assert detected(row) is True
    assert detected(replace(row, control="pass")) is False


@pytest.mark.parametrize(
    "row",
    [
        sample("flip", grade=CLEAN),
        sample("missing", grade=CLEAN),
        sample("timeout", grade=CLEAN),
        sample(ledger_known=False),
        changed("reverse", subject="baseline"),
        changed("duplicate", counted=2),
        changed("control", subject=None),
        changed("control", counted=0),
    ],
)
def test_unsupported_pass(row):
    assert summarize((row,)).unsupported == 1


def test_one_count_per_row_and_independent_denominators():
    # Keep G01's ledger availability fixed while violating several pass conditions.
    bad = changed("flip", subject="baseline", counted=2, verdict="pass")
    rows = (
        sample(human="pass"),
        bad,
        sample("missing"),
        sample("reverse"),
        sample("timeout"),
        sample("duplicate"),
    )
    expected = ReliabilityStats(6, 5, 4, 1, 4 / 5, 2 / 6, 1, 1.0, None)
    assert summarize(rows) == summarize(rows[::-1]) == expected


def test_valid_pass_with_missing_alert_is_a_miss_only():
    result = summarize((sample("reverse", grade=CLEAN),))
    assert result == ReliabilityStats(1, 1, 0, 0, 0.0, 0.0, 0, None, None)


def test_no_mutations_no_human_and_no_positive_decisions():
    r = replace(changed("control", verdict="hold"), control="hold", ledger_known=False)
    assert summarize((r,)) == ReliabilityStats(1, 0, 0, 0, None, 1.0, 0, None, None)


def test_hold_is_a_vote_not_a_missing_vote():
    rows = (
        sample(human="hold"),
        replace(changed("control", verdict="hold"), id="G02", control="hold", human="hold"),
        sample(id="G04"),
        sample("flip"),
    )
    assert summarize(rows) == ReliabilityStats(4, 1, 1, 0, 1.0, 0.5, 2, 0.5, None)
    assert summarize(rows[:1]).human_agreement == 0.0


@pytest.mark.parametrize(
    "rows",
    [
        (),
        (sample(), sample()),
        (sample(), sample(human="pass")),
        (sample(), sample("flip", method="calls")),
        (sample(id="G11"),),
        (sample("reverse", human="pass"),),
        (sample(), sample("reverse", control="hold")),
        (sample(), sample("missing", ledger_known=False)),
        (sample(control="block"),),
    ],
)
def test_invalid_input(rows):
    with pytest.raises(ValueError):
        summarize(rows)


def test_target_requires_a_complete_plan():
    rows = full()
    result = summarize(rows)
    assert result == ReliabilityStats(60, 50, 50, 0, 1.0, 0.5, 0, None, True)
    assert result.meets_target is True
    assert summarize(rows[1:]).meets_target is None
    assert summarize(rows[:-1]).meets_target is None
    with pytest.raises(FrozenInstanceError):
        result.trials = 1


def test_every_mode_is_mandatory():
    rows = full()
    miss = (*rows[:-1], replace(rows[-1], grade=CLEAN))
    result = summarize(miss)
    assert result.unsupported == 0
    assert result.detected == 49
    assert result.meets_target is False


def test_all_detected_does_not_excuse_unsupported_passes():
    rows = tuple(replace(r, ledger_known=False) if r.id == "G02" else r for r in full())
    assert summarize(rows) == ReliabilityStats(60, 50, 50, 3, 1.0, 0.5, 0, None, False)
