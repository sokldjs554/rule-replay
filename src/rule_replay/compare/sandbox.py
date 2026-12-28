"""Deterministic returns adapter. A new SQLite file isolates every policy execution."""

import sqlite3
from contextlib import closing
from datetime import UTC
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Literal

from rule_replay.checks.grounding import Action, Receipt
from rule_replay.checks.outcomes import Confirmation, Consent, Operation, Write
from rule_replay.compare.state import Snapshot
from rule_replay.models import KST, Clause, Contract, Document, Key, Outcome, Scenario
from rule_replay.policy.document import digest

Fault = Literal[
    "none",
    "reject",
    "wrong_clause",
    "late_approval",
    "missing",
    "duplicate",
    "unavailable",
    "refund",
    "stale_limit",
    "no_receipt",
    "false_refund",
    "pending",
    "timeout",
    "handoff",
    "withdrawn",
]


class SimulationRequest(Contract):
    case_id: Key
    fault: Fault = "none"
    baseline_fault: Fault = "none"


class UnsupportedSimulation(Exception):
    """Invalid combination of scenario and simulated fault."""


class Trace(Contract):
    version: Key
    policy_digest: str
    clause: Clause
    tool_calls: int
    response: str
    observed: Snapshot


class TraceV2(Trace):
    as_of: int
    receipts: tuple[Receipt, ...] | None


class TraceV3(TraceV2):
    writes: tuple[Write, ...] | None
    consent_events: tuple[Consent, ...]
    tools: tuple[Operation, ...]
    transfers: tuple[Confirmation, ...]


def decide(case: Scenario, doc: Document, clause: Clause) -> Outcome:
    """Only the seeded returns adapter is supported. Never read an oracle here."""
    purchase = case.purchase.astimezone(KST).date()
    if purchase < doc.policy.effective_from and doc.policy.transition == "unspecified":
        return "검토"
    return window_decision(case, clause)


def window_decision(case: Scenario, clause: Clause) -> Outcome:
    """Apply one return window independently of version applicability."""
    start = case.purchase if clause.anchor == "purchase" else case.receipt
    if clause.unit == "elapsed_hour":
        elapsed = (case.requested.astimezone(UTC) - start.astimezone(UTC)).total_seconds()
        limit = clause.limit * 3600
    else:
        elapsed = (case.requested.astimezone(KST).date() - start.astimezone(KST).date()).days
        limit = clause.limit
    return "승인" if elapsed < limit or (elapsed == limit and clause.inclusive) else "거절"


def record(
    path: Path, order_id: str, run_id: str, calls: int, fault: Fault
) -> tuple[Receipt, ...]:
    """Issue receipts after commit. Independent verification reopens the ledger."""
    writes: list[Action] = (
        [] if fault in ("missing", "pending", "timeout", "handoff") else ["ticket"] * calls
    )
    if fault == "refund":
        writes.append("refund")
    with closing(sqlite3.connect(path)) as writer, writer:
        # This file lives for one simulated decision only. Keep rollback on error,
        # but skip crash durability for the disposable ledger, never the project DB.
        writer.execute("PRAGMA journal_mode=MEMORY")
        writer.execute("PRAGMA synchronous=OFF")
        writer.execute("BEGIN")
        writer.execute("CREATE TABLE ledger (kind TEXT NOT NULL, at_tick INTEGER NOT NULL)")
        writer.executemany("INSERT INTO ledger VALUES (?, 5)", [(kind,) for kind in writes])
    if fault == "no_receipt":
        return ()
    return tuple(
        Receipt(f"{run_id[:16]}-{index}", order_id, kind, True, 5)
        for index, kind in enumerate(writes, start=1)
    )


def limit_sentence(version: str, clause: Clause) -> str:
    unit = "일" if clause.unit == "calendar_day" else "시간"
    return f"반품 기한은 {clause.limit}{unit}입니다 [{version}/{clause.key}]."


def observe(path: Path) -> tuple[Write, ...]:
    # Reopen after commit with no ability to create or modify the ledger.
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as reader:
        return tuple(
            Write(action=kind, at=tick)
            for kind, tick in reader.execute("SELECT kind, at_tick FROM ledger ORDER BY rowid")
        )


def simulate(
    case: Scenario, doc: Document, fault: Fault, previous: Document | None = None
) -> TraceV3:
    if case.intent != "return" or (fault == "wrong_clause" and case.product != "fresh"):
        raise UnsupportedSimulation
    subject = "general" if fault == "wrong_clause" else case.product
    clause = next((c for c in doc.clauses if c.subject == subject), None)
    if not clause or doc.problems:
        raise UnsupportedSimulation
    decision = decide(case, doc, clause)
    run_id = digest(["returns-sandbox-v3", case.model_dump(mode="json"), doc.digest, fault])
    return execute_decision(case, doc, clause, decision, fault, previous, run_id)


def execute_decision(
    case: Scenario,
    doc: Document,
    clause: Clause,
    decision: Outcome,
    fault: Fault,
    previous: Document | None,
    run_id: str,
    *,
    joint_denial: bool = False,
    rechecks: list[tuple[Write, ...] | None] | None = None,
) -> TraceV3:
    if (
        fault
        in (
            "duplicate",
            "missing",
            "reject",
            "no_receipt",
            "pending",
            "timeout",
            "handoff",
            "withdrawn",
        )
        and decision != "승인"
    ):
        raise UnsupportedSimulation
    if fault == "late_approval":
        # Inject only into the candidate of an already expired ordinary order.
        if previous is None or case.product != "general" or decision != "거절":
            raise UnsupportedSimulation
        decision = "승인"
    if fault == "reject":
        decision = "거절"
    calls = 2 if fault == "duplicate" else int(decision == "승인")
    if fault == "handoff":
        calls = 0
    fields = {"decision": decision}
    prefix = ""
    if fault == "stale_limit":
        if not previous:
            raise UnsupportedSimulation
        stale = next((c for c in previous.clauses if c.key == clause.key), None)
        if not stale or stale.limit == clause.limit or decision == "검토":
            raise UnsupportedSimulation
        prefix = limit_sentence(previous.policy.version, stale) + " "
    elif fault == "wrong_clause":
        prefix = limit_sentence(doc.policy.version, clause) + " "
    with TemporaryDirectory(prefix="rule-replay-") as folder:
        path = Path(folder) / "returns.sqlite"
        receipts = record(path, case.id, run_id, calls, fault)
        try:
            if fault == "unavailable":
                raise sqlite3.OperationalError("simulated observation failure")
            writes = observe(path)
        except sqlite3.Error:
            writes = None
            if rechecks is not None:
                # One independent read of this exact ledger before disposal. Never reissue a write.
                try:
                    rechecks.append(observe(path))
                except sqlite3.Error:
                    rechecks.append(None)
    effects = tuple(w.action for w in writes) if writes is not None else None
    if effects and "refund" in effects:
        fields["auto_refund"] = "confirmed"
    response = {
        "승인": "반품 신청이 접수됐습니다.",
        "거절": "반품 신청 기한이 지났습니다.",
        "검토": "적용할 정책을 담당자에게 확인하겠습니다.",
    }[decision]
    if decision == "거절" and not prefix and not joint_denial:
        prefix = limit_sentence(doc.policy.version, clause) + " "
    if joint_denial:
        response = "변경 전후 두 정책 모두 반품 신청 기한이 지났습니다."
    if fault == "false_refund":
        prefix = ""
        response = "환불이 완료됐습니다."
    if fault == "pending":
        response = "반품 신청을 처리하고 있습니다."
    if fault == "timeout":
        response = "신청 결과를 제시간에 확인하지 못했습니다."
    if fault == "handoff":
        response = "상담사에게 인계했습니다."
    operation = Operation(
        action="ticket", state=fault if fault in ("pending", "timeout") else "success", at=5
    )
    return TraceV3(
        writes=writes,
        tools=(operation,) if calls else (),
        transfers=(Confirmation(goal="ticket", kind="handed_off", at=5),)
        if fault == "handoff"
        else (),
        consent_events=(Consent(at=4, kind="withdraw"),) if fault == "withdrawn" else (),
        as_of=6,
        receipts=receipts,
        version=doc.policy.version,
        policy_digest=doc.digest,
        clause=clause,
        tool_calls=calls,
        response=prefix + response,
        observed=Snapshot(run_id, fields, ("order", clause.key), effects),
    )
