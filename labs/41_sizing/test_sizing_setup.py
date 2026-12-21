"""Check the public demo and lab 40 inputs before either new function exists."""

import json
import sys
from dataclasses import asdict

import pytest
import sizing_demo

from rule_replay.experiments.closure_bounds import assess
from rule_replay.experiments.closure_inputs import ClosureCounts
from rule_replay.experiments.sizing_types import Plan, examples


@pytest.mark.parametrize("name", list(examples()))
def test_preview_does_not_need_a_solution(name, monkeypatch, capsys):
    def forbidden(*args):
        pytest.fail("preview called an unfinished function")

    monkeypatch.setattr(sizing_demo, "plan_sample", forbidden)
    monkeypatch.setattr(sizing_demo, "minimum_n", forbidden)
    monkeypatch.setattr(sys, "argv", ["sizing_demo.py", "--case", name])
    sizing_demo.main()
    result = json.loads(capsys.readouterr().out)
    assert result["source"] == "synthetic" and result["release_evidence"] is False
    assert result["case"] == name
    assert result["scenario"] == asdict(examples()[name])
    assert result["criteria"] == dict(
        tail_alpha=0.05 / 3, risk_cap=0.01, coverage_floor=0.8, max_cases=10000
    )
    assert result["calibration_reference_only"] == asdict(ClosureCounts(3, 0, 0, 9))
    assert not {"plan", "total", "lab40"}.intersection(result)


@pytest.mark.parametrize(
    "argv",
    [
        ["--minimum", "error"],
        ["--adverse", "1"],
        ["--minimum", "escape", "--adverse", "1", "--check"],
        ["--case", "tight", "--minimum", "error", "--adverse", "0"],
    ],
)
def test_inconsistent_options_are_rejected(argv, monkeypatch):
    monkeypatch.setattr(sys, "argv", ["demo", *argv])
    with pytest.raises(SystemExit) as exc:
        sizing_demo.main()
    assert exc.value.code == 2


def test_demo_reports_raw_counts_and_retains_observed_risk(monkeypatch, capsys):
    example = Plan(603, 603, 19, ClosureCounts(602, 0, 1, 602), "within_budget")
    monkeypatch.setattr(sizing_demo, "plan_sample", lambda _: example)
    monkeypatch.setattr(sys, "argv", ["demo", "--case", "one-error", "--check"])
    sizing_demo.main()
    output = json.loads(capsys.readouterr().out)
    assert output["total"] == 1205
    assert output["lab40"]["issues"] == ["observed_unsafe"]
    assert not output["release_evidence"]


def test_no_projection_has_no_spurious_limits(monkeypatch, capsys):
    example = Plan(None, None, 19, None, "out_of_range")
    monkeypatch.setattr(sizing_demo, "plan_sample", lambda _: example)
    monkeypatch.setattr(sys, "argv", ["demo", "--case", "out-of-range", "--check"])
    sizing_demo.main()
    result = json.loads(capsys.readouterr().out)
    assert result["total"] is result["lab40"] is None


def test_reference_remains_insufficient():
    assert assess(ClosureCounts(3, 0, 0, 9)).issues == (
        "error_upper",
        "escape_upper",
        "coverage_lower",
    )
