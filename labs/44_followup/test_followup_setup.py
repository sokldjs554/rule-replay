"""Check the public data boundary and preview without supplying either student function."""

import json
import sys
from dataclasses import asdict, fields, replace
from typing import get_args

import followup_demo
import pytest

from rule_replay.experiments import rollout
from rule_replay.experiments.followup_inputs import (
    MAX_EXTRA,
    MIN_CANDIDATES,
    MIN_WINDOWS,
    Arm,
    Reading,
    Study,
    Tail,
    _checkpoint,
    checkpoints,
    simulate,
)

DIGEST = "7b973bf89253c3880f15d7ce4856c34c39008f344a28e7823f985d39c8f4946e"


def test_original_capture_and_scope():
    report = rollout.report()
    assert report.capture.digest == DIGEST
    assert (MIN_WINDOWS, MIN_CANDIDATES, report.capture.period_s) == (6, 200, 300)
    stats = report.stats
    assert (stats.trials, stats.passed, stats.unsafe, stats.incomplete) == (100, 96, 0, 4)
    points = checkpoints()
    assert set(points) == {f"{goal}-{i:02}" for goal in ("normal", "gap") for i in range(1, 21)}
    assert sum(point.original_ready for point in points.values()) == 36


@pytest.mark.parametrize(
    "case,total,base,candidate",
    [
        ("normal-04", 372, 3052, 4652),
        ("normal-07", 355, 3125, 5204),
        ("normal-17", 354, 3387, 5223),
        ("gap-16", 365, 3136, 6841),
    ],
)
def test_original_incomplete(case, total, base, candidate):
    point = checkpoints()[case]
    assert point.original_verdict == "incomplete" and not point.original_ready
    assert sum(w.candidate.count for w in point.history) == total
    last = point.history[-1]
    assert (last.baseline.p95_ns, last.candidate.p95_ns) == (base, candidate)
    assert last.baseline.errors == last.candidate.errors == 0


def test_pre_action_data_excludes_future_events_and_labels():
    assert {f.name for f in fields(Study)} == {"goal", "history", "extra", "budget"}
    assert {f.name for f in fields(Reading)} == {"slot", "baseline", "candidate", "critical"}
    assert {f.name for f in fields(Arm)} == {"count", "errors", "p95_ns"}
    points = checkpoints()
    for t in rollout.report().capture.rows:
        key = f"{t.scenario}-{t.number:02}"
        if key not in points:
            continue
        study = simulate(points[key])
        assert not study.extra
        assert [r.slot for r in study.history] == list(range(1, 7))
        for r, e in zip(study.history, t.events[3:9], strict=True):
            assert e.window.percent == 5 and e.window.mode == "normal"
            for name in ("baseline", "candidate"):
                assert asdict(getattr(r, name)) == getattr(e.window, name).model_dump(
                    exclude={"resolved"}
                )
            assert r.critical == e.window.critical


@pytest.mark.parametrize(
    "field,bad",
    [
        ("percent", 25),
        ("status", 409),
        ("stale", True),
        ("decision", "block"),
        ("generation", 2),
        ("served", ("v8", "v8")),
    ],
)
def test_reject_ineligible_checkpoint(field, bad):
    trial = rollout.report().capture.rows[0]
    steps = list(trial.steps)
    steps[3] = steps[3].model_copy(update={field: bad})
    with pytest.raises(ValueError):
        _checkpoint(trial.model_copy(update={"steps": tuple(steps)}))


@pytest.mark.parametrize("tail", get_args(Tail))
def test_synthetic_suffix_is_separate_and_immutable(tail):
    point = checkpoints()["gap-16"]
    before = asdict(point)
    study = simulate(point, tail, MAX_EXTRA)
    assert study.history == point.history
    assert len(study.extra) == {"none": 0, "rebuild": 7}.get(tail, 1)
    assert [r.slot for r in study.extra] == list(range(7, 7 + len(study.extra)))
    assert asdict(point) == before
    assert rollout.report().capture.digest == DIGEST


@pytest.mark.parametrize(
    "values", [(0, 0, 0), (5, 6, 0), (True, 0, 1), (1, -1, 5), (4, 0.0, 2), (1, 0, -1)]
)
def test_metrics_input(values):
    with pytest.raises(ValueError):
        Arm(*values)


@pytest.mark.parametrize(
    "changes",
    [
        {"budget": -1},
        {"budget": 8},
        {"budget": False},
        {"budget": 1.0},
        {"goal": "incident"},
        {"history": ()},
        {"extra": (Reading(8, None, None),)},
        {"extra": (Reading(6, None, None),)},
        {"extra": (None,)},
        {"extra": tuple(Reading(i, None, None) for i in range(7, 15))},
    ],
)
def test_study_input(changes):
    with pytest.raises(ValueError):
        replace(simulate(checkpoints()["normal-04"]), **changes)


@pytest.mark.parametrize("args", [[], ["--case", "gap-16", "--tail", "steady"]])
def test_demo_is_read_only_before_implementation(monkeypatch, capsys, args):
    def forbidden(*args, **kwargs):
        pytest.fail("preview attempted a learner function, sampling or a database connection")

    from rule_replay import db
    from rule_replay.release import monitor

    monkeypatch.setattr(db, "make_engine", forbidden)
    monkeypatch.setattr(monitor, "sample", forbidden)
    monkeypatch.setattr(followup_demo, "classify_window", forbidden)
    monkeypatch.setattr(followup_demo, "plan_followup", forbidden)
    monkeypatch.setattr(sys, "argv", ["demo", *args])
    followup_demo.main()
    out = json.loads(capsys.readouterr().out)
    assert not out["release_evidence"] and out["digest"] == DIGEST
    assert "plan" not in out and "signals" not in out
    if args:
        assert out["recorded"]["history"][-1]["slot"] == 6
        assert out["hypothetical"]["extra"][0]["slot"] == 7
    else:
        assert set(out["incomplete"]) == {"normal-04", "normal-07", "normal-17", "gap-16"}


def test_recorded_degradation_flags_match_current_monitor():
    from rule_replay.release import monitor

    windows = [
        e.window
        for trial in rollout.report().capture.rows
        if trial.scenario in ("normal", "gap")
        for e in trial.events
        if e.window and e.window.percent == 5 and e.window.mode == "normal"
    ]
    assert len(windows) == 240
    assert all(monitor.degraded(w.baseline, w.candidate) == w.degraded for w in windows)
