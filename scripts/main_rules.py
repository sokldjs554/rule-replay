"""Check effective main rules. --apply only creates the repository's named ruleset."""

import argparse
import json
import subprocess
import sys
from pathlib import Path

REPO = "repos/sokldjs554/rule-replay"
POLICY = Path(__file__).resolve().parents[1] / ".github/main-policy.ruleset.json"
CHECKS = {"policy-evaluation", "backend", "web"}


def enforced(rules):
    if not any(rule["type"] == "pull_request" for rule in rules):
        return False
    for rule in rules:
        if rule["type"] != "required_status_checks":
            continue
        params = rule["parameters"]
        if params.get("strict_required_status_checks_policy") is not True:
            continue
        contexts = {
            check["context"]
            for check in params["required_status_checks"]
            if check.get("integration_id") == 15368
        }
        if CHECKS <= contexts:
            return True
    return False


def configure(read, create):
    if enforced(read()):
        return True
    if create is None:
        return False
    policy = json.loads(POLICY.read_text(encoding="utf-8"))
    if (
        policy["target"] != "branch"
        or policy["conditions"] != {"ref_name": {"include": ["refs/heads/main"], "exclude": []}}
        or policy["enforcement"] != "active"
        or policy.get("bypass_actors")
        or not enforced(policy["rules"])
    ):
        raise ValueError("Unexpected main ruleset. Review the policy before applying.")
    create(policy)
    return enforced(read())


def api(path, payload=None):
    cmd = ["gh", "api", "--hostname", "github.com", f"{REPO}/{path}"]
    if payload is not None:
        cmd.extend(["--method", "POST", "--input", "-"])
    return json.loads(
        subprocess.check_output(cmd, input=json.dumps(payload).encode() if payload else None)
    )


def create_ruleset(policy):
    if any(item["name"] == policy["name"] for item in api("rulesets?per_page=100")):
        raise RuntimeError("Named ruleset already exists. Review it in Settings → Rules.")
    api("rulesets", policy)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="Create the ruleset if missing")
    args = parser.parse_args()
    try:
        ok = configure(lambda: api("rules/branches/main"), create_ruleset if args.apply else None)
    except (OSError, subprocess.CalledProcessError, RuntimeError, ValueError) as error:
        print(error, file=sys.stderr)
        return 2
    print(
        "main: PR and required Actions checks verified" if ok else "main: required rules missing"
    )
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
