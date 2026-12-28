import json
import runpy
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def configure():
    return runpy.run_path(str(ROOT / "scripts/main_rules.py"))["configure"]


@pytest.mark.parametrize("change", ["no_pr", "missing_web", "foreign_app", "outdated_base"])
def test_missing_or_partial_protection_never_reports_success(configure, change):
    policy = json.loads((ROOT / ".github/main-policy.ruleset.json").read_text())
    rules = policy["rules"]
    status = next(x["parameters"] for x in rules if x["type"] == "required_status_checks")
    if change == "no_pr":
        rules = [x for x in rules if x["type"] != "pull_request"]
    if change == "missing_web":
        status["required_status_checks"] = [
            x for x in status["required_status_checks"] if x["context"] != "web"
        ]
    if change == "foreign_app":
        status["required_status_checks"][0]["integration_id"] = 123
    if change == "outdated_base":
        status["strict_required_status_checks_policy"] = False
    assert not configure(lambda: rules, None)


def test_activation_rechecks_github_and_never_duplicates_a_rule(configure):
    active = []

    def create(policy):
        assert not active
        assert policy["conditions"]["ref_name"] == {"include": ["refs/heads/main"], "exclude": []}
        assert policy["enforcement"] == "active"
        active.extend(policy["rules"])

    assert not configure(lambda: [], lambda policy: None)
    assert configure(lambda: active, create)
    assert configure(lambda: active, create)
