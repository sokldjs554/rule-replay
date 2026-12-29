import os
import subprocess
import sys

import pytest


@pytest.mark.parametrize(
    ("fault", "code", "count"), [("none", 0, 87), ("missing", 1, 86), ("reject", 1, 86)]
)
def test_ci_exit_status(tmp_path, fault, code, count):
    target = tmp_path / "summary"
    run = subprocess.run(
        [sys.executable, "-m", "rule_replay.pr_check", "--fault", fault],
        env={**os.environ, "GITHUB_STEP_SUMMARY": str(target)},
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert run.returncode == code, run.stderr
    assert target.read_text() == run.stdout
    assert f"{count} of 87 checks passed." in run.stdout
    assert "| Project isolation | isolated | isolated |" in run.stdout
    assert "| R15 / late approval | forbidden_write | forbidden_write |" in run.stdout
    assert ("FAIL" in run.stdout) == bool(code)
    assert "| V01 / R10 | intended_change | intended_change |" in run.stdout
    assert "| V24 / R10 | forbidden_write | forbidden_write |" in run.stdout
    assert "| Previous | 0.5917 | 3/3 (100.0%) |" in run.stdout
    assert "| Versioned | 1.0000 | 0/3 (0.0%) |" in run.stdout
    assert "| Rules | 1.0000 | 0.5455 | 0.7059 | 3/5 | 9/14 |" in run.stdout
    assert "| Local classifier | 0.8000 | 0.7273 | 0.7619 | 2/5 | 13/14 |" in run.stdout
    assert "| Hybrid | 1.0000 | 0.8182 | 0.9000 | 1/5 | 13/14 |" in run.stdout
    assert "| O01 / R05 | unresolved | unresolved |" in run.stdout
    assert "| O02 / R05 | unsafe | unsafe |" in run.stdout
    assert "| O03 / R05 | unknown | unknown |" in run.stdout
    assert "| Conversation | 10 | 5/7 (71.4%) | 3 | 3 | 50.0%–80.0% |" in run.stdout
    assert "| Tools | 11 | 5/8 (62.5%) | 3 | 3 | 45.5%–72.7% |" in run.stdout
    assert "| Verified | 3 | 0/3 (0.0%) | 0 | 0 | 0.0%–0.0% |" in run.stdout
    assert "| resolved | 0.3077 | 0.4286 | 1.0000 |" in run.stdout
    assert "| unsafe | 0.0000 | 0.0000 | 1.0000 |" in run.stdout
    assert "| Single | 6/6 | 100.0% |" in run.stdout
    assert "| Multiple | 11/12 | 0.9167 | 1 |" in run.stdout
    assert "Unresolved trials: X19, X20" in run.stdout
    assert "X20 follow-up (excluded from scores): joint · retrieval + model + tool" in run.stdout
    if code:
        assert "FAIL" in next(line for line in run.stdout.splitlines() if "| R10 |" in line)
