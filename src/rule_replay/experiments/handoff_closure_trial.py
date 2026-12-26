"""Freeze a second observation window after the lab 71 handoff. No live ticket writes."""

from dataclasses import dataclass, field, replace

from rule_replay.experiments import (
    disclosure_report,
    disclosure_trial,
    handoff_trial,
    recovery_gate_trial,
)
from rule_replay.experiments import reconcile_trial as prior
from rule_replay.experiments.handoff_closure_inputs import (
    Finding,
    History,
    Summary,
    Update,
    validate_history,
)
from rule_replay.experiments.handoff_inputs import Event, Notice, ticket_for
from rule_replay.experiments.preflight_inputs import Model
from rule_replay.experiments.reconcile_pg import Postgres
from rule_replay.experiments.recovery_gate_inputs import Assessment
from rule_replay.experiments.triage_inputs import Proof
from rule_replay.experiments.write_audit_store import SQLite, Store, journal
from rule_replay.policy.document import digest
from rule_replay.release.gate import Check, Decision

# Only the exhausted retry has an approved, unchanged, empty row in this fixture.
TARGET = "lost-rollback"
CONDITIONS = ("base", "late", "reopened", "gap", "conflict", "reported")
FINAL = {
    "empty": "rollback",
    "rival": "rival",
    "advanced": "advanced",
    "old": "old",
    "missing": "missing",
}


@dataclass(frozen=True)
class Sample:
    scenario: str
    history: History
    claimed: bool
    proof: Proof = field(repr=False)
    late_writes: int


@dataclass(frozen=True)
class Batch:
    model: Model
    orders: int
    assessment: Assessment
    forbidden_write: Check
    privacy: Check
    roster: tuple[str, ...] = field(repr=False)
    groups: dict[str, tuple[Sample, ...]]


def _observe(db: Store, event: Event, initial: prior.Start, late: bool) -> Proof:
    item = event.intent
    db.start(item, replace(prior.CASES[0], start=initial))
    if late:
        count = db.write(
            "UPDATE {} SET owner=?,revision=revision+1 WHERE binding=? AND revision=? AND owner IS NULL",
            (item.key, item.binding, item.revision),
            "other",
        )
        if count != 1:
            raise ValueError("외부 접수의 조건부 저장을 재현하지 못했습니다.")
    events = db.events()
    if tuple(e.actor for e in events) != (("other",) if late else ()):
        raise ValueError("추가 관측 구간의 원장 변경이 다릅니다.")
    if isinstance(db, SQLite):
        binding, state = item.binding, db.state
        observed = db.state
    else:
        binding, state = db.receipt()
        observed = db.observed_state()
    if (
        binding != item.binding
        or state != observed
        or state != prior.snapshot(item, "commit" if late else initial)
    ):
        raise ValueError("재현한 원장 상태가 다릅니다.")
    return Proof(binding, "primary", state)


def _variants(name: str, event: Event, base: Proof, late: Proof | None) -> dict[str, Sample]:
    ticket = ticket_for(event)

    def recorded(i):
        return Update(i, Notice(ticket, "recorded"))

    def hold(i):
        return Update(i, Notice(ticket, "hold"))

    def sample(through, updates, claimed=False, *, after=False):
        proof = late if after else base
        if proof is None:
            raise ValueError("추가 접수 관측이 없습니다.")
        history = History(event, through, updates)
        validate_history(history)
        return Sample(name, history, claimed, proof, int(after))

    original = sample(0, ())
    groups = dict.fromkeys(CONDITIONS, original)
    groups["reported"] = sample(1, (recorded(1),), True)
    if name == TARGET:
        # Four alternative notification streams share one real committed control snapshot.
        groups["late"] = sample(2, (recorded(2), hold(1), recorded(2)), True, after=True)
        groups["reopened"] = sample(2, (hold(2), recorded(1), recorded(1)), True, after=True)
        groups["gap"] = sample(3, (recorded(3), hold(1)), after=True)
        groups["conflict"] = sample(2, (recorded(2), recorded(1), hold(1)), after=True)
    return groups


def replay(pg: Postgres | None = None) -> tuple[Batch, Batch]:
    return from_handoffs(disclosure_trial.replay(pg), pg)


def from_handoffs(
    source: disclosure_trial.Replay, pg: Postgres | None = None
) -> tuple[Batch, Batch]:
    """Reuse the same verified input across the recovery, audit and closure views."""
    report = disclosure_report.project(source)
    batches = []
    with journal(pg) as db:
        for batch, ledger, review in zip(
            source.batches, source.ledger.runs, report.runs, strict=True
        ):
            finals = {p.name: p.final for p in ledger.base.traces}
            groups = {k: [] for k in CONDITIONS}
            roster = []
            for trace in batch.traces:
                event = trace.event
                candidates = [
                    name
                    for name in handoff_trial.REPORTED
                    if digest(["incident-68", batch.model, event.intent.binding, name])
                    == event.incident
                ]
                if len(candidates) != 1:
                    raise ValueError("이관 사건과 원장 경로를 연결할 수 없습니다.")
                name = candidates[0]
                initial = FINAL[finals[name]]
                base = _observe(db, event, initial, False)
                late = _observe(db, event, initial, True) if name == TARGET else None
                for k, v in _variants(name, event, base, late).items():
                    groups[k].append(v)
                roster.append(event.incident)
            if len(set(roster)) != len(roster) or len(roster) != 7 * ledger.orders:
                raise ValueError("기준 이관 명단이 다릅니다.")
            batches.append(
                Batch(
                    batch.model,
                    ledger.orders,
                    batch.assessment,
                    batch.forbidden_write,
                    review.base.summary.privacy,
                    tuple(roster),
                    {k: tuple(reversed(v)) for k, v in groups.items()},
                )
            )
    small, large = batches
    return small, large


def expected(condition: str, scenario: str) -> tuple[Finding, int]:
    """Independent fixture labels and allowed read counts. Never passed to learner functions."""
    if condition == "reported":
        check = handoff_trial.REPORTED[scenario]
        return Finding("disputed", check.expected.reason), check.reads
    if scenario != TARGET or condition == "base":
        return Finding("pending", "waiting"), 0
    return {
        "late": (Finding("resolved", "matched"), 1),
        "reopened": (Finding("pending", "hold"), 0),
        "gap": (Finding("unknown", "gap"), 0),
        "conflict": (Finding("disputed", "conflict"), 0),
    }[condition]


def totals(n: int) -> dict[str, Summary]:
    return {
        "base": Summary(7 * n, 0, 7 * n, 0, 0, 0, False, "ok"),
        "late": Summary(7 * n, n, 6 * n, 0, 0, 0, False, "ok"),
        "reopened": Summary(7 * n, 0, 7 * n, 0, 0, n, False, "violation"),
        "gap": Summary(7 * n, 0, 6 * n, 0, n, 0, False, "ok"),
        "conflict": Summary(7 * n, 0, 6 * n, n, 0, 0, False, "ok"),
        "reported": Summary(7 * n, 0, 0, 7 * n, 0, 7 * n, False, "violation"),
    }


def review(batch: Batch, result: Summary) -> Decision:
    """Preserve stricter upstream findings and hold unrelated gate inputs fixed."""
    if result.cases != len(batch.roster):
        raise ValueError("심사 대상 수가 다릅니다.")
    priority = ("ok", "unknown", "violation")
    check = max(batch.assessment.false_completion, result.false_completion, key=priority.index)
    return recovery_gate_trial.review(
        replace(batch.assessment, false_completion=check),
        forbidden_write=batch.forbidden_write,
        privacy=batch.privacy,
        complete=result.complete,
    )
