"""Evidence and CLI checks that run before a learner submits either function."""

import json
import sys

import contrast_demo
import pytest

from rule_replay import db
from rule_replay.experiments import rollout
from rule_replay.experiments.contrast_inputs import BUCKETS, Capture, capture, contrasts
from rule_replay.experiments.followup import plan_followup
from rule_replay.experiments.followup_inputs import Arm, Reading, Study, checkpoints
from rule_replay.policy.document import digest
from rule_replay.release import monitor

CASES = ("normal-04", "normal-07", "normal-17", "gap-16")


def test_capture_matches_selected_public_trials():
    data = capture()
    assert not data.release_evidence
    assert data.archive == rollout.report().capture.digest
    assert data.base_commit == "410e1d65cc8d6cec9ad3cbe93491805c732d3f79"
    assert data.source == "28d9a24ee05a8a6bde3bb408deb057252dba9420c6a501e179086881f2cc727a"
    assert tuple(map(monitor.bucket, data.conversations)) == BUCKETS == (0, 10, 99)
    assert set(contrasts()) == set(CASES)
    assert len({r.release_id for r in data.rows}) == 4


@pytest.mark.parametrize("key", CASES)
def test_real_extra_samples_and_archive_stay_separate(key):
    row = next(r for r in capture().rows if r.case == key)
    point = checkpoints()[key]
    assert point.original_verdict == "incomplete" and not point.original_ready
    for window in (row.seventh, row.error_window, row.control_window):
        for arm in (window.baseline, window.candidate):
            assert arm.count > 0 and arm.p95_ns >= 0
            assert arm.resolved + arm.errors == arm.count
        assert window.baseline.count + window.candidate.count == 1200
    assert row.error_window.candidate.count == row.seventh.candidate.count
    assert row.error_window.candidate.errors > 0
    assert not row.gap_window.baseline and not row.gap_window.candidate
    assert row.control_window.slot == row.gap_window.slot == 8
    assert row.initial.before.revision == 9
    assert row.shared.revision == row.errors.before.revision == 10
    assert row.gap.before.revision == row.control.before.revision == 11
    assert row.control_window.degraded == (key == "normal-07")


@pytest.mark.parametrize("key", CASES)
@pytest.mark.parametrize("name", ["error_window", "seventh"])
def test_compare_the_seventh_reading_with_lab_44(key, name):
    row = next(r for r in capture().rows if r.case == key)
    point = checkpoints()[key]
    window = getattr(row, name)
    base, can = window.baseline, window.candidate
    reading = Reading(
        window.slot,
        Arm(base.count, base.errors, base.p95_ns),
        Arm(can.count, can.errors, can.p95_ns),
        window.critical,
    )
    plan = plan_followup(Study(point.goal, point.history, (reading,)))
    assert plan.slot == 7
    if name == "seventh":
        assert row.shared.ready
        assert plan.action == ("probe_gap" if key == "gap-16" else "recheck")
    else:
        assert plan.action == "rollback"
        assert row.errors.event == "rollback"


@pytest.mark.parametrize(
    "change",
    [
        lambda d: d.update(archive="0" * 64),
        lambda d: d.update(period_s=301),
        lambda d: d.update(release_evidence=True),
        lambda d: d["conversations"].reverse(),
        lambda d: d["rows"].pop(),
        lambda d: d["rows"].__setitem__(1, d["rows"][0]),
        lambda d: d["rows"][0].update(prefix="a" * 64),
        lambda d: d["rows"][0]["gap_window"].update(slot=7),
        lambda d: d["rows"][0]["gap_window"].update(baseline=d["rows"][0]["seventh"]["baseline"]),
        lambda d: d["rows"][0]["shared"].update(step="advance"),
        lambda d: d["rows"][0]["seventh"]["candidate"].update(count=3),
        lambda d: d["rows"][0]["errors"]["after"].update(status=200),
        lambda d: d["rows"][0]["control"]["after"]["served"].reverse(),
    ],
)
def test_modified_export_is_not_the_public_capture(change):
    data = capture().model_dump(mode="json")
    change(data)
    data.pop("digest")
    data["digest"] = digest(data)
    with pytest.raises(ValueError):
        Capture.model_validate(data)


@pytest.mark.parametrize("args", [[], ["--case", "normal-07"]])
def test_offline_preview_needs_no_implementation(monkeypatch, capsys, args):
    def forbidden(*args, **kwargs):
        pytest.fail("Preview attempted sampling, a release store or learner code")

    monkeypatch.setattr(db, "make_engine", forbidden)
    monkeypatch.setattr(monitor, "sample", forbidden)
    monkeypatch.setattr(contrast_demo, "classify_attempt", forbidden)
    monkeypatch.setattr(contrast_demo, "assess_contrast", forbidden)
    monkeypatch.setattr(sys, "argv", ["demo", *args])
    contrast_demo.main()
    output = json.loads(capsys.readouterr().out)
    assert not output["release_evidence"]
    assert set(output["cases"]) == ({"normal-07"} if args else set(CASES))
    for case in output["cases"].values():
        assert "audit" not in case and "outcomes" not in case
        assert ("record" in case) == bool(args)
