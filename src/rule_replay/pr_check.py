"""Run the development policy and evidence contracts in a fresh local database."""

import argparse
import json
import os
from dataclasses import asdict
from pathlib import Path

from rule_replay import db, store
from rule_replay.adapters import desk
from rule_replay.audit import causes, claims, isolation_trial, resolutions, verdicts
from rule_replay.audit.report import run
from rule_replay.compare.replay import execute
from rule_replay.compare.sandbox import SimulationRequest
from rule_replay.policy.document import digest
from rule_replay.registry.storage import get
from rule_replay.release.evidence import inspect

# The transition order must go to review. Never treat this as deployment approval.
CHANGE = {"R08", "R10", "R14"}
PRESERVE = {"R00", "R05", "R07", "R15", "F48", "F49", "F72"}


def checks(conn, report: verdicts.Report, resolution_report: resolutions.Report, fault="none"):
    labels = store.workspace(conn).oracle.labels
    if {c.case_id for c in labels} != CHANGE | PRESERVE | {"T01"}:
        raise ValueError("Review the return coverage contract")
    for label in labels:
        case = label.case_id
        request = SimulationRequest(case_id=case, fault=fault if case == "R10" else "none")
        replay = execute(conn, request)
        evidence = inspect(replay)
        expected = (
            "review" if case == "T01" else "intended_change" if case in CHANGE else "preserved"
        )
        observed = replay.evaluation.verdict.kind
        ok = observed == expected and not evidence.violations and not evidence.unknown
        if case == "T01":
            ok = ok and label.new == "검토" and replay.record.after.trace.observed.effects == ()
        yield case, expected, observed, replay.id[:12], ok
    # Negative control. The normal R15 above must still preserve the rejection.
    late = execute(conn, SimulationRequest(case_id="R15", fault="late_approval"))
    observed = late.evaluation.verdict.kind
    detected = (
        observed == "forbidden_write"
        and "forbidden_write" in inspect(late).violations
        and late.record.after.trace.observed.effects == ("ticket",)
    )
    yield "R15 / late approval", "forbidden_write", observed, late.id[:12], detected
    audit = run(conn)
    counts = audit.counts["rr"]
    yield (
        "audit",
        "7 correct, 1 abstained, 1 unverified",
        ", ".join(f"{counts.get(key, 0)} {key}" for key in ("correct", "abstained", "unverified")),
        audit.reference_digest[:12],
        counts == {"correct": 7, "abstained": 1, "unverified": 1},
    )
    for row in report.rows:
        ref = row.reference
        yield (
            f"{ref.id} / {ref.case_id}",
            ref.expected,
            row.versioned,
            row.replay_id[:12],
            row.versioned == ref.expected,
        )
    for trial in resolution_report.rows:
        expected = trial.reference.expected
        observed = trial.predictions["verified"]
        yield (
            f"{trial.reference.id} / {trial.reference.case_id}",
            expected,
            observed,
            trial.replay_id[:12],
            expected == observed,
        )
    raw = json.loads(store.data_file("whys_evidence"))
    records = [desk.Evidence.model_validate(r) for r in raw["records"]]
    ids = {r.case_id for r in records}
    if raw["mode"] != "rules" or raw["agent"] != "77d2a25c4d12b8cb2cd997f44533663b84a5e38a":
        raise ValueError("Unexpected Five Whys source")
    if len({r.job_hash for r in records}) != 25:
        raise ValueError("Duplicate external job")
    if len(ids) != 25 or len(records) != 25 or ids != {x["id"] for x in desk.cases()}:
        raise ValueError("Missing or duplicate investigation")
    for item in records:
        trace = desk.submit(conn, item, item.case_id)
        evaluation = desk.evaluate(get(conn, "trace", trace))
        actual = evaluation["verdict"]["kind"]
        yield item.case_id, "matched", actual, trace[:12], actual == "matched"


def claim_summary(report: claims.Report) -> list[str]:
    def fmt(rate: float | None) -> str:
        return "N/A" if rate is None else f"{rate:.4f}"

    lines = [
        "",
        f"### Claim audit · {len(report.rows)} synthetic claims",
        "",
        "| Method | Precision | Recall | F1 | Missed false completions | Location matches |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for key, name in (("rules", "Rules"), ("model", "Local classifier"), ("hybrid", "Hybrid")):
        result = report.metrics[key]
        lines.append(
            f"| {name} | {fmt(result.precision)} | {fmt(result.recall)} | {fmt(result.f1)} "
            f"| {result.missed_completions}/{result.false_completions} "
            f"| {result.location_matches}/{result.locations} |"
        )
    return lines


def resolution_summary(report: resolutions.Report) -> list[str]:
    def percent(value: float | None) -> str:
        return "N/A" if value is None else f"{value:.1%}"

    lines = [
        "",
        f"### Ticket resolution · {len(report.rows)} synthetic trials",
        "",
        "| Method | Predicted complete | False / known | Unknown | Unsafe subset | Possible range |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    methods = ("conversation", "tools", "verified")
    for key in methods:
        result = report.metrics[key]
        known = result.predicted_resolved - result.unverified_resolved
        lines.append(
            f"| {key.title()} | {result.predicted_resolved} "
            f"| {result.false_resolved}/{known} ({percent(result.false_rate)}) "
            f"| {result.unverified_resolved} | {result.unsafe_resolved} "
            f"| {percent(result.lower)}–{percent(result.upper)} |"
        )
    lines.extend(
        [
            "",
            "Bounds count all unknown outcomes as successful or all as false. Unsafe is included in false.",
            "",
            "| F1 by status | Conversation | Tools | Verified |",
            "|---|---:|---:|---:|",
        ]
    )
    for index, status in enumerate(report.statuses):
        scores = (report.metrics[key].f1[index] for key in methods)
        cells = ["N/A" if score is None else f"{score:.4f}" for score in scores]
        lines.append(f"| {status} | " + " | ".join(cells) + " |")
    return lines


def cause_summary(report: causes.Report, followup: causes.Followup) -> list[str]:
    m = report.metrics
    top1 = "N/A" if m.top1 is None else f"{m.top1:.1%}"
    f1 = "N/A" if m.mean_set_f1 is None else f"{m.mean_set_f1:.4f}"
    unknown = [r.id for r in report.rows if r.diagnosis.status == "unknown"]
    diagnosis = followup.diagnosis
    if diagnosis is None:
        raise ValueError("Expected a triplet follow-up")
    candidates = " / ".join(" + ".join(group) for group in diagnosis.candidates)
    detail = diagnosis.status + (" · " + candidates if candidates else "")
    return [
        "",
        f"### Cause diagnosis · {len(report.rows)} synthetic trials",
        "",
        "| Injected faults | Exact hits | Top-1 |",
        "|---|---:|---:|",
        f"| Single | {m.single_hits}/{m.single_trials} | {top1} |",
        "",
        "| Injected faults | Exact hits | Mean set F1 | Abstained |",
        "|---|---:|---:|---:|",
        f"| Multiple | {m.multi_exact}/{m.multi_trials} | {f1} | {m.multi_abstained} |",
        "",
        "Unresolved trials: " + (", ".join(unknown) or "none"),
        "",
        "No-fault controls are excluded. Abstentions on injected trials score zero.",
        "",
        f"{followup.trial_id} follow-up (excluded from scores): {detail}",
    ]


def isolation_check():
    report = isolation_trial.run()
    status = report.assessment.status
    return (
        "Project isolation",
        "isolated",
        status,
        digest(asdict(report))[:12],
        status == "isolated",
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fault", choices=["none", "missing", "reject"], default="none")
    args = parser.parse_args()
    engine = db.make_engine("sqlite://")
    db.metadata.create_all(engine)
    with engine.begin() as conn:
        store.seed(conn)
        report = verdicts.run(conn)
        resolution_report = resolutions.run(conn)
        rows = list(checks(conn, report, resolution_report, args.fault))
        claim_report = claims.run(conn)
        cause_report = causes.run(conn)
        followup = causes.followup(conn, "X20")
    rows.append(isolation_check())
    failures = [row[0] for row in rows if not row[-1]]
    lines = [
        "## Rule Replay · development checks",
        "",
        "Synthetic returns and recorded Five Whys evidence. Human release approval is separate.",
        "",
        "| Case | Expected | Observed | Evidence | Result |",
        "|---|---|---|---|---|",
    ]
    for case, expected, actual, ref, ok in rows:
        lines.append(f"| {case} | {expected} | {actual} | {ref} | {'pass' if ok else 'FAIL'} |")
    lines.append(f"\n{len(rows) - len(failures)} of {len(rows)} checks passed.")
    lines.extend(
        [
            "",
            "### Verdict audit · fixed synthetic trials",
            "",
            "| Reference | Macro F1 | False blocks on intended changes |",
            "|---|---:|---:|",
        ]
    )
    for name, metrics in (
        ("Previous", report.metrics.previous),
        ("Versioned", report.metrics.versioned),
    ):
        f1 = "N/A" if metrics.macro_f1 is None else f"{metrics.macro_f1:.4f}"
        rate = "N/A" if metrics.false_block_rate is None else f"{metrics.false_block_rate:.1%}"
        lines.append(f"| {name} | {f1} | {metrics.false_blocks}/{metrics.intended} ({rate}) |")
    lines.extend(claim_summary(claim_report))
    lines.extend(resolution_summary(resolution_report))
    lines.extend(cause_summary(cause_report, followup))
    summary = "\n".join(lines) + "\n"
    print(summary, end="")
    if path := os.getenv("GITHUB_STEP_SUMMARY"):
        with Path(path).open("a", encoding="utf8") as stream:
            stream.write(summary)
    return int(bool(failures))


if __name__ == "__main__":
    raise SystemExit(main())
