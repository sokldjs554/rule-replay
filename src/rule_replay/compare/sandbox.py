"""Deterministic returns adapter. A new SQLite file isolates every policy execution."""

import sqlite3
from contextlib import closing
from datetime import UTC
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Literal

from rule_replay.compare.state import Snapshot
from rule_replay.models import KST, Clause, Contract, Document, Key, Outcome, Scenario
from rule_replay.policy.document import digest

Fault = Literal["none", "reject", "wrong_clause", "missing", "duplicate", "unavailable", "refund"]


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


def decide(case: Scenario, doc: Document, clause: Clause) -> Outcome:
    """Only the seeded returns adapter is supported. Never read an oracle here."""
    purchase = case.purchase.astimezone(KST).date()
    if purchase < doc.policy.effective_from and doc.policy.transition == "unspecified":
        return "검토"
    start = case.purchase if clause.anchor == "purchase" else case.receipt
    if clause.unit == "elapsed_hour":
        elapsed = (case.requested.astimezone(UTC) - start.astimezone(UTC)).total_seconds()
        limit = clause.limit * 3600
    else:
        elapsed = (case.requested.astimezone(KST).date() - start.astimezone(KST).date()).days
        limit = clause.limit
    return "승인" if elapsed < limit or (elapsed == limit and clause.inclusive) else "거절"


def record(path: Path, calls: int, fault: Fault) -> None:
    """A simulated tool acknowledgement can diverge from what the store commits."""
    with closing(sqlite3.connect(path)) as writer, writer:
        writer.execute("CREATE TABLE ledger (kind TEXT NOT NULL)")
        for _ in range(calls):
            if fault != "missing":
                writer.execute("INSERT INTO ledger VALUES ('ticket')")
        if fault == "refund":
            writer.execute("INSERT INTO ledger VALUES ('refund')")


def observe(path: Path) -> tuple[str, ...]:
    # Reopen after commit with no ability to create or modify the ledger.
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as reader:
        return tuple(r[0] for r in reader.execute("SELECT kind FROM ledger ORDER BY rowid"))


def simulate(case: Scenario, doc: Document, fault: Fault) -> Trace:
    if case.intent != "return" or (fault == "wrong_clause" and case.product != "fresh"):
        raise UnsupportedSimulation
    subject = "general" if fault == "wrong_clause" else case.product
    clause = next((c for c in doc.clauses if c.subject == subject), None)
    if not clause or doc.problems:
        raise UnsupportedSimulation
    decision = decide(case, doc, clause)
    if fault in ("duplicate", "missing", "reject") and decision != "승인":
        raise UnsupportedSimulation
    if fault == "reject":
        decision = "거절"
    calls = 2 if fault == "duplicate" else int(decision == "승인")
    fields = {"decision": decision}
    with TemporaryDirectory(prefix="rule-replay-") as folder:
        path = Path(folder) / "returns.sqlite"
        record(path, calls, fault)
        try:
            if fault == "unavailable":
                raise sqlite3.OperationalError("simulated observation failure")
            effects = observe(path)
        except sqlite3.Error:
            effects = None
    if effects and "refund" in effects:
        fields["auto_refund"] = "confirmed"
    response = {
        "승인": "반품 신청이 접수됐습니다.",
        "거절": "반품 신청 기한이 지났습니다.",
        "검토": "적용할 정책을 담당자에게 확인하겠습니다.",
    }[decision]
    run_id = digest([case.model_dump(mode="json"), doc.digest, fault])
    return Trace(
        version=doc.policy.version,
        policy_digest=doc.digest,
        clause=clause,
        tool_calls=calls,
        response=response,
        observed=Snapshot(run_id, fields, ("order", clause.key), effects),
    )
