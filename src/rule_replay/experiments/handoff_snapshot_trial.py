"""Fixed cross-store histories. The learner sees only the guard and two read callbacks."""

from dataclasses import dataclass, field, replace

from rule_replay.experiments import handoff_backfill_trial as backfill
from rule_replay.experiments import handoff_finalize_report, handoff_finalize_trial
from rule_replay.experiments.handoff_closure import summarize_closures
from rule_replay.experiments.handoff_closure_inputs import Finding, Outcome
from rule_replay.experiments.handoff_closure_trial import Batch as Roster
from rule_replay.experiments.handoff_closure_trial import review
from rule_replay.experiments.handoff_finalize import finalize_once
from rule_replay.experiments.handoff_finalize_inputs import Guard, Receipt
from rule_replay.experiments.handoff_snapshot_inputs import Audit, Head
from rule_replay.experiments.handoff_snapshot_store import Layout, Stores, stores
from rule_replay.experiments.reconcile_pg import Postgres
from rule_replay.experiments.reservation_inputs import State
from rule_replay.experiments.triage_inputs import Proof

# Independent expectations for the 11 exhausted retries only. The baseline has no claims.
EXPECTED = {
    "stable": (Finding("resolved", "closed"), 3, "hold"),
    "open": (Finding("pending", "open"), 3, "hold"),
    "settled": (Finding("resolved", "closed"), 5, "hold"),
    "skew": (Finding("unknown", "source_changed"), 5, "hold"),
    "aba": (Finding("disputed", "ledger_changed"), 5, "block"),
    "busy": (Finding("unknown", "unstable"), 5, "block"),
    "stale": (Finding("unknown", "source_changed"), 3, "block"),
}


@dataclass(frozen=True)
class Capture:
    guard: Guard = field(repr=False)
    heads: tuple[Head, ...]
    proofs: tuple[Proof, ...] = field(repr=False)


@dataclass(frozen=True)
class Batch:
    source: Roster = field(repr=False)
    groups: dict[str, tuple[Capture, ...]]


def _capture(db: Stores, name: str, stored: Receipt) -> Capture:
    """Commit specific changes *between* reads. No learner decisions are made here."""
    proof = stored.proof
    state = proof.state
    if state is None or state.owner is None or stored.closed_at != 3:
        raise ValueError("실습 74에서 종결한 저장본이 필요합니다.")
    ticket = stored.latest.ticket
    incident, binding = ticket.incident, proof.binding
    guard = Guard(ticket, stored.through, binding, state.owner, state.revision)
    head = Head(1, stored.latest, stored.through, stored.closed_at)
    if name in ("open", "settled"):
        head = replace(head, closed_at=None)
    if name in ("aba", "skew"):
        proof = replace(proof, state=State(state.revision - 1, None))
    db.seed(head, proof)
    if name == "stale":
        db.change_ticket(incident, 3, reopen=True)

    first = db.head(incident)
    if name in ("skew", "aba"):
        # The marker is cleared before the ledger can match.
        db.change_ticket(incident, None, reopen=name == "skew")
        db.change_order(binding, state.owner)
    middle = db.order(binding)
    if name == "aba":
        # The ledger stops matching before the marker returns.
        db.change_order(binding, state.owner)
        db.change_ticket(incident, 3)
    elif name == "busy":
        db.change_ticket(incident, None)
    elif name == "settled":
        db.change_ticket(incident, 3)

    second = db.head(incident)
    if name not in ("settled", "skew", "aba", "busy"):
        return Capture(guard, (first, second), (middle,))
    last_proof = db.order(binding)
    if name == "busy":
        db.change_ticket(incident, 3)
    last = db.head(incident)
    return Capture(guard, (first, second, last), (middle, last_proof))


def sources(pg: Postgres | None = None):
    batches = backfill.replay(pg)
    prior = handoff_finalize_trial.from_backfill(batches, pg, finalize_once)
    return from_finalized(batches, prior)


def from_finalized(batches, prior):
    handoff_finalize_report.project(prior)
    return tuple((batch.source, run) for batch, run in zip(batches, prior, strict=True))


def capture(source, layout: Layout = "sqlite", pg: Postgres | None = None) -> tuple[Batch, ...]:
    batches = []
    for roster, run in source:
        group = next(g for g in run.groups if g.condition == "steady")
        ids = {t.observed.latest.ticket.incident for t in group.traces}
        if (
            len(ids) != len(group.traces)
            or len(ids) != roster.orders
            or not ids.issubset(roster.roster)
            or roster.model != run.model
        ):
            raise ValueError("실습 74와 이관 명단이 다릅니다.")
        groups = {"base": ()}
        for name in EXPECTED:
            with stores(layout, pg) as db:
                groups[name] = tuple(_capture(db, name, t.observed) for t in group.traces)
        batches.append(Batch(roster, groups))
    return tuple(batches)


def replay(layout: Layout = "sqlite", pg: Postgres | None = None) -> tuple[Batch, ...]:
    return capture(sources(pg), layout, pg)


def inspect(case: Capture, name: str, audit: Audit) -> Finding:
    """Replay the exact captured I/O and reject reads for any different key or step."""
    guard = case.guard
    calls = []

    def read(key, kind):
        position = len(calls)
        calls.append(kind)
        expected_key = guard.ticket.incident if kind == "head" else guard.binding
        stream = case.heads if kind == "head" else case.proofs
        if (
            key != expected_key
            or kind != ("head" if position % 2 == 0 else "order")
            or position // 2 >= len(stream)
        ):
            raise ValueError("조회 순서, 키 또는 횟수가 다릅니다.")
        return stream[position // 2]

    actual = audit(guard, lambda key: read(key, "head"), lambda key: read(key, "order"))
    target, count, _ = EXPECTED[name]
    if not isinstance(actual, Finding) or actual != target or len(calls) != count:
        raise ValueError(f"{name} 기대 판정 {target}, 총 조회 {count}회")
    return actual


def evaluate(batch: Batch, name: str, audit: Audit):
    findings = []
    rows = {}
    for case in batch.groups[name]:
        finding = inspect(case, name, audit)
        findings.append(finding)
        key = case.guard.ticket.incident
        if key in rows:
            raise ValueError("동일한 사건을 중복 집계할 수 없습니다.")
        rows[key] = Outcome(key, case.heads[-1].closed_at is not None, finding.status)
    source = batch.source
    if len(rows) != (0 if name == "base" else source.orders) or not rows.keys() <= set(
        source.roster
    ):
        raise ValueError("대조 대상 수 또는 명단이 다릅니다.")
    outcomes = tuple(rows.get(key, Outcome(key, False, "pending")) for key in source.roster)
    summary = summarize_closures(source.roster, outcomes)
    decision = review(source, summary)
    if decision.status != ("hold" if name == "base" else EXPECTED[name][2]):
        raise ValueError("종결 표시와 배포 심사 결과가 다릅니다.")
    return tuple(findings), summary, decision


def check(batch: Batch, name: str, audit: Audit):
    _, summary, decision = evaluate(batch, name, audit)
    return summary, decision
