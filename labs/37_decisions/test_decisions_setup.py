"""Run these checks before implementing anything."""

import json
from dataclasses import asdict
from pathlib import Path

from decisions_demo import BASELINE, CANDIDATE, public_rows

from rule_replay.experiments import trace_model, trace_prompt
from rule_replay.experiments.comparison import compare_runs
from rule_replay.holdout import trace_calibration, traces
from rule_replay.holdout.scoring import score
from rule_replay.policy.document import digest


def test_same_case_result_despite_changed_predictions():
    assert compare_runs(BASELINE, CANDIDATE).paired.both_fail == 3
    assert BASELINE[0].case_id != CANDIDATE[0].case_id


def test_public_examples_use_only_published_rules():
    data = json.loads(Path(__file__).with_name("public_pilot.json").read_bytes())
    assert data["scope"] == "public-development" and data["release_evidence"] is False
    assert data["instructions"] == digest(trace_prompt.INSTRUCTIONS)
    assert data["model"] == trace_model.MODEL
    assert tuple(row["name"] for row in data["observations"]) == trace_prompt.PUBLIC
    items = traces.references()
    for row in data["observations"]:
        assert row["rules"] == json.loads(
            json.dumps(trace_calibration.predict(items[row["name"]]))
        )
        for version in ("v1", "v2"):
            fields = row[version]["fields"]
            assert set(fields) == set(row["rules"])
            assert row[version]["status"] == "ok"
            assert None not in fields.values()


def test_recorded_comparison_can_be_scored_without_model():
    data = json.loads(Path(__file__).with_name("public_pilot.json").read_bytes())
    before, after = public_rows()
    assert asdict(score(before)) == data["v1"]
    assert asdict(score(after)) == data["v2"]
    assert asdict(compare_runs(before, after)) == data["comparison"]
