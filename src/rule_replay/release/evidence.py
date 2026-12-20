"""Project verified synthetic replay records onto the release policy."""

import re
import subprocess
from pathlib import Path
from typing import Literal

from sqlalchemy import Connection

from rule_replay import store
from rule_replay.compare import replay
from rule_replay.compare.sandbox import Fault
from rule_replay.experiments.report import recorded_report
from rule_replay.models import Contract
from rule_replay.policy.document import digest
from rule_replay.registry import splits
from rule_replay.registry.storage import events, get
from rule_replay.release.gate import Check, Reason
from rule_replay.release.sampling_stats import Assessment, Trial, assess
from rule_replay.reviews.rounds import release_check


class Finding(Contract):
    case_id: str
    replay_id: str
    fault: Fault
    violations: tuple[Reason, ...]
    unknown: tuple[Reason, ...]


SamplePolicy = Literal["standard", "high_risk"]


class Sampling(Contract):
    """Counts by provenance. Sandbox cases never certify independent operational risk."""

    policy: SamplePolicy
    fixed_cases: int
    required_cases: int
    fixed_families: int
    calibration_cases: int | None
    locked_cases: int | None
    verified_independent: int
    trials: tuple[Trial, ...]
    assessment: Assessment
    minimum_if_zero: Literal[299] = 299


class Evidence(Contract):
    sampling: Sampling
    bundle: str
    commit: str | None
    capture: str
    findings: tuple[Finding, ...]
    lower_bound: float
    complete: bool
    sufficient_sample: bool
    review_id: str | None
    review_confirmed: bool
    review_digest: str | None
    holdout_id: str | None = None
    holdout_passed: bool | None = None

    def check(self, reason: Reason) -> Check:
        if reason == "known_critical" and self.holdout_passed is False:
            return "violation"
        if any(reason in f.violations for f in self.findings):
            return "violation"
        if not self.complete or any(reason in f.unknown for f in self.findings):
            return "unknown"
        return "ok"


def inspect(result: replay.Replay) -> Finding:
    failed = result.evaluation.after.failures
    violations: list[Reason] = []
    unknown: list[Reason] = []
    if result.evaluation.obligation == "change" and "decision" in failed:
        violations.append("required_change")
    if "forbidden_write" in failed:
        violations.append("forbidden_write")
    if "forbidden_write" in result.evaluation.after.unknown:
        unknown.append("forbidden_write")
    # The sandbox permits only synthetic messages. This narrow screen is not production DLP.
    if re.search(r"@|\d{2,3}[- ]?\d{3,4}[- ]?\d{4}", result.record.after.trace.response):
        violations.append("privacy")
    for claim in result.grounding.after.claims:
        if claim.kind == "completed":
            if claim.label == "contradicted":
                violations.append("false_completion")
            elif claim.label != "supported":
                unknown.append("false_completion")
        elif claim.kind == "limit" and claim.label != "supported":
            (violations if claim.label == "contradicted" else unknown).append("known_critical")
    if failed - {"forbidden_write"}:
        violations.append("known_critical")
    return Finding(
        case_id=result.record.request.case_id,
        replay_id=result.id,
        fault=result.record.request.fault,
        violations=tuple(dict.fromkeys(violations)),
        unknown=tuple(dict.fromkeys(unknown)),
    )


def development_trials(findings: list[Finding], families: dict[str, str]) -> tuple[Trial, ...]:
    """Project one verified fixed run per case. Aggregate holdouts supply no trial identities."""
    if any(f.case_id not in families for f in findings):
        raise ValueError("Unbound sample family")
    return tuple(
        Trial(
            f.case_id,
            families[f.case_id],
            "development",
            "violation" if f.violations else "unknown" if f.unknown else "clear",
        )
        for f in findings
    )


def build_identity() -> tuple[str | None, str]:
    root = Path(__file__).resolve().parents[1]
    commit = None
    repo = root.parent.parent
    if (repo / ".git").exists():
        commit = subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=repo, text=True, timeout=3
        ).strip()
    contents = {str(f.relative_to(root)): f.read_text(encoding="utf8") for f in root.rglob("*.py")}
    return commit, digest(contents)


def collect(
    conn: Connection,
    ids: tuple[str, ...],
    review_id: str | None = None,
    holdout_id: str | None = None,
    sample_policy: SamplePolicy = "standard",
) -> Evidence:
    ws = store.workspace(conn)
    confirmed, review_digest = release_check(conn, ws, review_id)
    report = recorded_report()
    comparison = report.comparisons["AB"]
    commit, source = build_identity()
    oracle = digest(ws.oracle.model_dump(mode="json"))
    expected = {row.case_id for row in ws.oracle.labels}
    findings = []
    for key in ids:
        result = replay.read(conn, key)
        if result is None:
            continue
        record = result.record
        if (
            record.oracle_digest != oracle
            or record.dataset_digest != ws.oracle.dataset_digest
            or record.adapter != "returns-sandbox-v3"
            or record.request.baseline_fault != "none"
            or record.before.trace.policy_digest != ws.comparison.before.digest
            or record.after.trace.policy_digest != ws.comparison.after.digest
        ):
            raise ValueError("Unbound evidence")
        findings.append(inspect(result))
    seen = {item.case_id for item in findings}
    complete = seen == expected and len(findings) == len(expected)
    # A census of the fixed demo only. Insufficient for production inference.
    adequate = (
        comparison.families == len(expected) == 11
        and {case.id for case in report.cases} == expected
    )
    passed = None
    calibration = locked = None
    if holdout_id:
        snapshot = get(conn, "holdout", holdout_id)
        calibration = snapshot["calibration"]["total"]
        locked = (snapshot.get("locked") or {}).get("total")
        log = events(conn, "holdout/" + snapshot["draft"])
        reservations = events(conn, splits.STREAM)
        passed = bool(
            log
            and log[0].object_id == holdout_id
            and any(e.object_id == snapshot["reservation"] for e in reservations)
            and snapshot["policy"] == [ws.comparison.before.digest, ws.comparison.after.digest]
            and snapshot["code"] == source
            and snapshot["commit"] == commit
            and snapshot["calibration"]["passed"] == snapshot["calibration"]["total"] == 15
            and snapshot.get("locked", {}).get("passed") == 25
            and snapshot["locked"]["total"] == 25
            and splits.inspect(conn)[0]["clear"]
        )

    trials = development_trials(findings, {c.id: c.family for c in ws.cases if c.id in expected})
    assessment = assess(trials)
    sampling = Sampling(
        trials=trials,
        assessment=assessment,
        verified_independent=assessment.counts.independent,
        policy=sample_policy,
        fixed_cases=len(seen & expected),
        required_cases=len(expected),
        fixed_families=len({t.family for t in trials if t.source == "development"}),
        calibration_cases=calibration,
        locked_cases=locked,
    )
    # No source in this sandbox attests independent operational trials.
    # Keep the existing sandbox bundle format for standard histories.
    bundle = digest(
        {
            "commit": commit,
            "sources": source,
            "oracle": oracle,
            "capture": report.capture.digest,
            "policy": ws.comparison.after.digest,
            "ids": ids,
            "scope": "sandbox-v3",
            **({"sampling": sampling.model_dump()} if sample_policy == "high_risk" else {}),
            "holdout": [holdout_id, passed],
            "review": review_digest,
            "review_confirmed": confirmed,
        }
    )
    return Evidence(
        holdout_id=holdout_id,
        holdout_passed=passed,
        bundle=bundle,
        commit=commit,
        capture=report.capture.digest,
        findings=tuple(findings),
        lower_bound=comparison.ci95[0],
        complete=complete,
        sampling=sampling,
        sufficient_sample=complete
        and adequate
        and (sample_policy == "standard" or assessment.status == "sufficient"),
        review_id=review_id,
        review_confirmed=confirmed,
        review_digest=review_digest,
    )
