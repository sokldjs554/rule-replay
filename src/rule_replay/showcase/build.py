"""Export a narrow view of fresh synthetic executions. Never read a configured database."""

import json
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Literal

from sqlalchemy import Connection

from rule_replay import db, results, store
from rule_replay.compare import replay
from rule_replay.experiments import (
    boundary_report,
    corroboration_report,
    deadline_report,
    deferred_report,
    disclosure_report,
    disclosure_trial,
    handoff_attribution_report,
    handoff_attribution_trial,
    handoff_backfill_report,
    handoff_backfill_trial,
    handoff_closure_report,
    handoff_closure_trial,
    handoff_containment_report,
    handoff_containment_trial,
    handoff_cutoff_report,
    handoff_cutoff_trial,
    handoff_finalize,
    handoff_finalize_report,
    handoff_finalize_trial,
    handoff_promotion_report,
    handoff_promotion_trial,
    handoff_report,
    handoff_snapshot_report,
    handoff_snapshot_trial,
    policy_report,
    preflight_report,
    probe_report,
    reconcile_report,
    repair_report,
    reservation_report,
    residual_report,
    retest_report,
    retry_report,
    return_report,
    safeguard_report,
    switch_report,
    triage_report,
)
from rule_replay.models import Contract, Outcome
from rule_replay.release import service
from rule_replay.release.alert_inputs import Failure
from rule_replay.release.alert_policy import decide
from rule_replay.showcase.inputs import FILES, Check, Manifest, asset, observe
from rule_replay.showcase.parity import check_build

ROOT = Path(__file__).resolve().parents[3]
SCENARIOS = (
    ("R10", "none"),
    ("R10", "missing"),
    ("R10", "duplicate"),
    ("R10", "unavailable"),
    ("R10", "refund"),
    ("R05", "reject"),
)


class Side(Contract):
    version: Literal["v7", "v8"]
    days: int
    expected: Outcome
    actual: Outcome
    response: Literal[
        "반품 신청이 접수됐습니다.",
        "반품 기한은 7일입니다 [v7/standard]. 반품 신청 기한이 지났습니다.",
        "반품 기한은 14일입니다 [v8/standard]. 반품 신청 기한이 지났습니다.",
    ]
    calls: int
    expected_tickets: int
    tickets: int | None
    refunds: int | None


class Sample(Contract):
    case: Literal["R10", "R05"]
    fault: Literal["none", "missing", "duplicate", "unavailable", "refund", "reject"]
    before: Side
    after: Side
    verdict: Literal["intended_change", "regression", "review", "forbidden_write"]
    completion: Literal["supported", "contradicted", "unknown"] | None
    resolution: Literal["resolved", "unresolved", "unknown"]
    gate: Literal["hold", "block"]
    reasons: tuple[
        Literal["false_completion", "known_critical", "policy", "approval", "forbidden_write"], ...
    ]


def project(item: replay.Evidence) -> Side:
    trace = item.trace
    effects = trace.observed.effects
    return Side(
        version=trace.version,
        days=item.expected_clause.limit,
        expected=item.expected.fields["decision"],
        actual=trace.observed.fields["decision"],
        response=trace.response,
        calls=trace.tool_calls,
        expected_tickets=item.expected.effects.count("ticket"),
        tickets=None if effects is None else effects.count("ticket"),
        refunds=None if effects is None else effects.count("refund"),
    )


def sample(conn: Connection, case: str, fault: str, commit: str) -> Sample:
    result = service.verify(conn, service.Start(case_id=case, fault=fault))
    if result.evidence.commit != commit or result.scope != "sandbox":
        raise ValueError("Release metadata does not match the build")
    ref = next(f for f in result.evidence.findings if f.case_id == case)
    run = replay.read(conn, ref.replay_id)
    if run is None or run.record.request.fault != fault or run.record.request.case_id != case:
        raise ValueError("Missing source evidence")
    # The six fixed responses contain at most one completion claim.
    completions = [c.label for c in run.grounding.after.claims if c.kind == "completed"]
    if len(completions) != int(fault != "reject") or run.resolution.after.goal != "ticket":
        raise ValueError("Unexpected claim count or goal in the public replay")
    return Sample(
        completion=completions[0] if completions else None,
        resolution=run.resolution.after.status,
        case=case,
        fault=fault,
        before=project(run.record.before),
        after=project(run.record.after),
        verdict=run.evaluation.verdict.kind,
        gate=result.decision.status,
        reasons=result.decision.reasons,
    )


def revision() -> str:
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=ROOT, text=True, timeout=10).strip()

    if git(
        "status",
        "--porcelain",
        "--untracked-files=all",
        "--",
        "src/rule_replay",
        "web/showcase",
        "web/public/mark.svg",
        "pyproject.toml",
        "uv.lock",
    ):
        raise ValueError("데모 빌드에 쓰이는 소스에 커밋되지 않은 변경이 있습니다.")
    return git("rev-parse", "HEAD")


def alert_examples() -> list[dict]:
    examples = []
    for status, wait in ((429, 7), (503, 60), (503, 61), (200, None), (None, None)):
        for attempt in range(1, 5):
            plan = decide(Failure(attempt, status, wait))
            examples.append(
                dict(
                    status=status,
                    retry_after=wait,
                    attempt=attempt,
                    action=plan.action,
                    delay=plan.delay,
                )
            )
    return examples


def evidence(commit: str) -> bytes:
    engine = db.make_engine("sqlite://")
    try:
        db.metadata.create_all(engine)
        with engine.begin() as conn:
            store.seed(conn)
            rows = [
                sample(conn, case, fault, commit).model_dump(mode="json")
                for case, fault in SCENARIOS
            ]
    finally:
        engine.dispose()
    handoffs = disclosure_trial.replay()
    histories = handoff_closure_trial.from_handoffs(handoffs)
    backfill = handoff_backfill_trial.from_closures(histories)
    finalized = handoff_finalize_trial.from_backfill(
        backfill, None, handoff_finalize.finalize_once
    )
    snapshots = handoff_snapshot_trial.capture(
        handoff_snapshot_trial.from_finalized(backfill, finalized)
    )
    cutoff = handoff_cutoff_trial.capture(snapshots)
    promotions = handoff_promotion_trial.from_cutoff(cutoff)
    sources = handoff_attribution_trial.from_promotion(promotions)
    doc = dict(
        commit=commit,
        read_only=True,
        release_evidence=False,
        samples=rows,
        results=results.measure(),
        alert_examples=alert_examples(),
        policy_pairs=policy_report.report().model_dump(mode="json"),
        policy_repairs=repair_report.report().model_dump(mode="json"),
        return_triage=triage_report.report().model_dump(mode="json"),
        return_handoff=handoff_report.report().model_dump(mode="json"),
        return_recovery_gate=handoffs.recovery.model_dump(mode="json"),
        return_write_audit=handoffs.ledger.model_dump(mode="json"),
        return_disclosure=disclosure_report.project(handoffs).model_dump(mode="json"),
        return_handoff_closure=handoff_closure_report.project(histories).model_dump(mode="json"),
        return_handoff_backfill=handoff_backfill_report.project(backfill).model_dump(mode="json"),
        return_handoff_finalize=handoff_finalize_report.project(finalized).model_dump(mode="json"),
        return_handoff_snapshot=handoff_snapshot_report.project(snapshots).model_dump(mode="json"),
        return_handoff_cutoff=handoff_cutoff_report.project(cutoff).model_dump(mode="json"),
        return_handoff_promotion=handoff_promotion_report.project(promotions).model_dump(
            mode="json"
        ),
        return_handoff_attribution=handoff_attribution_report.project(sources).model_dump(
            mode="json"
        ),
        return_handoff_containment=handoff_containment_report.project(
            handoff_containment_trial.from_attribution(promotions, sources)
        ).model_dump(mode="json"),
        return_deferred=deferred_report.report().model_dump(mode="json"),
        return_reconcile=reconcile_report.report().model_dump(mode="json"),
        return_reservation=reservation_report.report().model_dump(mode="json"),
        ledger_preflight=preflight_report.report().model_dump(mode="json"),
        model_switch=switch_report.report().model_dump(mode="json"),
        return_boundary=boundary_report.report().model_dump(mode="json"),
        return_retest=retest_report.report().model_dump(mode="json"),
        return_corroboration=corroboration_report.report().model_dump(mode="json"),
        return_residual=residual_report.report().model_dump(mode="json"),
        return_retry=retry_report.report().model_dump(mode="json"),
        return_deadline=deadline_report.report().model_dump(mode="json"),
        return_probe=probe_report.report().model_dump(mode="json"),
        return_holdout=return_report.report().model_dump(mode="json"),
        policy_safeguards=safeguard_report.report().model_dump(mode="json"),
    )
    return (json.dumps(doc, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode()


def _render() -> tuple[Manifest, dict[str, bytes]]:
    """Use the current checkout as the reference, never the candidate's own manifest."""
    commit = revision()
    data = {"evidence.json": evidence(commit)}
    for name in FILES:
        if name == "evidence.json":
            continue
        path = ROOT / "web" / ("public" if name == "mark.svg" else "showcase") / name
        if path.is_symlink():
            raise ValueError("Unexpected link in demo assets")
        data[name] = path.read_bytes()
    # The same ES module and scoped styles render the app and the five-file static site.
    for name, source in (
        ("app.js", "results-panel.js"),
        ("demo.css", "results-panel.css"),
        ("app.js", "policy-panel.js"),
        ("demo.css", "policy-panel.css"),
        ("app.js", "triage-panel.js"),
        ("app.js", "handoff-panel.js"),
        ("app.js", "recovery-gate-panel.js"),
        ("app.js", "write-audit-panel.js"),
        ("app.js", "disclosure-panel.js"),
        ("app.js", "handoff-closure-panel.js"),
        ("app.js", "handoff-results.js"),
        ("demo.css", "triage-panel.css"),
        ("demo.css", "handoff-panel.css"),
        ("demo.css", "recovery-gate-panel.css"),
        ("demo.css", "write-audit-panel.css"),
        ("demo.css", "disclosure-panel.css"),
        ("demo.css", "handoff-closure-panel.css"),
        ("demo.css", "handoff-cutoff-panel.css"),
        ("demo.css", "handoff-promotion-panel.css"),
        ("demo.css", "containment-panel.css"),
        ("app.js", "deferred-panel.js"),
        ("demo.css", "deferred-panel.css"),
        ("app.js", "reconcile-panel.js"),
        ("demo.css", "reconcile-panel.css"),
        ("app.js", "reservation-panel.js"),
        ("demo.css", "reservation-panel.css"),
        ("app.js", "preflight-panel.js"),
        ("demo.css", "preflight-panel.css"),
        ("app.js", "switch-panel.js"),
        ("demo.css", "switch-panel.css"),
        ("app.js", "boundary-panel.js"),
        ("demo.css", "boundary-panel.css"),
        ("app.js", "retest-panel.js"),
        ("demo.css", "retest-panel.css"),
        ("app.js", "corroboration-panel.js"),
        ("demo.css", "corroboration-panel.css"),
        ("app.js", "residual-panel.js"),
        ("demo.css", "residual-panel.css"),
        ("app.js", "retry-panel.js"),
        ("demo.css", "retry-panel.css"),
        ("app.js", "deadline-panel.js"),
        ("demo.css", "deadline-panel.css"),
        ("app.js", "probe-panel.js"),
        ("demo.css", "probe-panel.css"),
        ("app.js", "holdout-panel.js"),
        ("demo.css", "holdout-panel.css"),
        ("app.js", "repair-panel.js"),
        ("demo.css", "repair-panel.css"),
    ):
        path = ROOT / "web" / "showcase" / source
        if path.is_symlink():
            raise ValueError("Unexpected link in demo assets")
        data[name] = path.read_bytes() + b"\n" + data[name]
    if data["index.html"].count(b"__COMMIT__") != 1 or revision() != commit:
        raise ValueError("Checkout or demo template changed")
    data["index.html"] = data["index.html"].replace(b"__COMMIT__", commit.encode("ascii"))
    manifest = Manifest(commit=commit, files=tuple(asset(k, data[k]) for k in FILES))
    return manifest, data


def _check(reference: Manifest, site: Path) -> Check:
    result = check_build(reference, observe(site))
    if revision() != reference.commit:
        raise ValueError("검증 중 Git 커밋이 변경됐습니다.")
    return result


def verify_site(site: Path) -> tuple[Manifest, Check]:
    """Rebuild the trusted reference without modifying the candidate."""
    reference, _ = _render()
    return reference, _check(reference, site)


def build(output: Path) -> Manifest:
    """Expose only a verified directory. Keep the inventory outside the served tree."""
    if output.exists():
        raise FileExistsError(f"새 출력 경로를 선택하세요. {output}")
    manifest, data = _render()
    output.mkdir(parents=True)
    with TemporaryDirectory(dir=output) as tmp:
        site = Path(tmp) / "site"
        site.mkdir()
        for name in FILES:
            (site / name).write_bytes(data[name])
        result = _check(manifest, site)
        if not result.matches:
            raise ValueError("데모 빌드 불일치 · " + ", ".join(result.reasons))
        (output / "manifest.json").write_bytes(
            (manifest.model_dump_json(indent=2) + "\n").encode("utf8")
        )
        site.rename(output / "site")
    return manifest
