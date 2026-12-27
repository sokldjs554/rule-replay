"""Run fixed SQL schedules on the same 11 closed cases. Keep the 77-case roster intact."""

from dataclasses import dataclass, field
from itertools import count

from rule_replay.experiments import handoff_snapshot_report, handoff_snapshot_trial
from rule_replay.experiments.handoff_closure import summarize_closures
from rule_replay.experiments.handoff_closure_inputs import Finding, Outcome
from rule_replay.experiments.handoff_closure_trial import Batch, review
from rule_replay.experiments.handoff_cutoff_inputs import Audit, Coverage, Pair, Scan
from rule_replay.experiments.handoff_finalize_inputs import Guard
from rule_replay.experiments.handoff_snapshot_store import Layout, Stores, stores
from rule_replay.experiments.reconcile_pg import Postgres

# Independent expectations for this exact schedule, in the original roster order.
CLOSED = Finding("resolved", "closed")
OUTSIDE = Finding("unknown", "outside")
EXPECTED = {
    "stable": Coverage((CLOSED,) * 11, 23, 23),
    "expired": Coverage((OUTSIDE,) * 11, 23, 23),
    "split": Coverage((OUTSIDE,) * 11),
    "late": Coverage((CLOSED,) * 10 + (OUTSIDE,), 24, 24),
    "aba": Coverage((Finding("unknown", "unstable"),) + (CLOSED,) * 10),
    "revised": Coverage((CLOSED,) * 10 + (Finding("disputed", "ledger_changed"),)),
    "missing": Coverage((Finding("unknown", "missing"),) + (CLOSED,) * 10),
}


@dataclass(frozen=True)
class Schedule:
    cutoff: int
    rows: tuple[Pair, ...]


@dataclass(frozen=True)
class Trial:
    sources: tuple[Batch, ...] = field(repr=False)
    guards: tuple[Guard, ...] = field(repr=False)
    schedules: dict[str, Schedule]


def _record(db: Stores, cases, name: str) -> Schedule:
    # The sequencer records operation order, never elapsed milliseconds.
    ticks = count(1)
    guards = tuple(c.guard for c in cases)
    for c in cases:
        db.seed(c.heads[-1], c.proofs[-1])

    first, last = {}, {}

    def begin(group):
        for g in group:
            key = g.ticket.incident
            first[key] = Scan(next(ticks), db.head(key), next(ticks), db.order(g.binding))

    def finish(group):
        for g in reversed(group):
            key = g.ticket.incident
            order_at, proof = next(ticks), db.order(g.binding)
            last[key] = Scan(next(ticks), db.head(key), order_at, proof)

    if name == "split":
        begin(guards[:1])
        next(ticks)  # a free tick between the two passes
        finish(guards[:1])
        cutoff = next(ticks)
        begin(guards[1:])
        next(ticks)
        finish(guards[1:])
    elif name == "late":
        begin(guards[:-1])
        cutoff = next(ticks)
        begin(guards[-1:])
        next(ticks)
        finish(guards)
    else:
        begin(guards)
        key = guards[0].ticket.incident
        if name == "aba":
            db.change_ticket(key, None)
            next(ticks)
        cutoff = next(ticks)
        if name == "aba":
            db.change_ticket(key, 3)
            next(ticks)
        elif name == "revised":
            db.change_order(guards[-1].binding, guards[-1].owner)
            next(ticks)
        finish(guards[1:] if name == "missing" else guards)
        if name == "expired":
            cutoff = next(ticks)
    # Arrival order is intentionally opposite to the review roster.
    return Schedule(cutoff, tuple(Pair(k, first[k], last.get(k)) for k in reversed(first)))


def capture(batches, layout: Layout = "sqlite", pg: Postgres | None = None) -> Trial:
    handoff_snapshot_report.project(batches)
    cases = tuple(c for b in batches for c in b.groups["stable"])
    guards = tuple(c.guard for c in cases)
    if (
        len(guards) != 11
        or len({g.ticket.incident for g in guards}) != 11
        or len({g.binding for g in guards}) != 11
    ):
        raise ValueError("실습 75에서 종결된 서로 다른 사건과 주문 11건이 필요합니다.")
    schedules = {}
    for name in EXPECTED:
        with stores(layout, pg) as db:
            schedules[name] = _record(db, cases, name)
    return Trial(tuple(b.source for b in batches), guards, schedules)


def replay(layout: Layout = "sqlite", pg: Postgres | None = None) -> Trial:
    return capture(handoff_snapshot_trial.replay(layout, pg), layout, pg)


def check(trial: Trial, name: str, audit: Audit):
    schedule = trial.schedules[name]
    result = audit(trial.guards, schedule.rows, schedule.cutoff)
    if not isinstance(result, Coverage) or result != EXPECTED[name]:
        raise ValueError(f"{name} 사건 순서, 심사 시각 판정 또는 전체 구간이 다릅니다.")
    # All 11 cases were claimed closed on entry. Never discard a claim on missing evidence.
    claims = {
        g.ticket.incident: f.status for g, f in zip(trial.guards, result.findings, strict=True)
    }
    reviews = []
    for batch in trial.sources:
        rows = tuple(Outcome(k, k in claims, claims.get(k, "pending")) for k in batch.roster)
        summary = summarize_closures(batch.roster, rows)
        decision = review(batch, summary)
        if decision.status != ("block" if summary.unsupported else "hold"):
            raise ValueError("종결 근거와 배포 심사 결과가 다릅니다.")
        reviews.append((summary, decision))
    return result, tuple(reviews)
