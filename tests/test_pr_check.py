import os
import subprocess
import sys

import pytest


@pytest.mark.parametrize(
    ("fault", "code", "count"), [("none", 0, 37), ("missing", 1, 36), ("reject", 1, 36)]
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
    assert f"{count} of 37 checks passed." in run.stdout
    assert ("FAIL" in run.stdout) == bool(code)
    if code:
        assert "FAIL" in next(line for line in run.stdout.splitlines() if "| R10 |" in line)
