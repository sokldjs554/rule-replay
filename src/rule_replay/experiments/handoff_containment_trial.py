"""Replay the original 18 lost replies and isolate monitor and concurrent write controls."""

from dataclasses import dataclass, field, replace

from rule_replay.experiments import (
    handoff_attribution_report,
    handoff_attribution_trial,
    handoff_promotion_report,
    handoff_promotion_trial,
)
from rule_replay.experiments.handoff_attribution_inputs import Ticket
from rule_replay.experiments.handoff_attribution_store import Journal
from rule_replay.experiments.handoff_containment_inputs import (
    Attempt,
    Plan,
    Recover,
    Review,
    Sample,
    Stats,
    Undo,
    validate_review,
)
from rule_replay.experiments.handoff_containment_store import approval_cleared, restore
from rule_replay.experiments.handoff_promotion_inputs import Review as Promotion
from rule_replay.experiments.handoff_promotion_inputs import Route
from rule_replay.experiments.reconcile_pg import Postgres
from rule_replay.policy.document import digest

# Synthetic statistics, never measured latency or traffic.
BASE = Stats(1000, 10, 100)
EDGE = Stats(100, 3, 150)
ERRORS = Stats(100, 4, 100)
SLOW = Stats(100, 0, 151)
CRITICAL = Plan("restore", "critical", 8)
PAIR = Plan("restore", "degraded", 8)
WATCH = Plan("watch", "observe")
GAP = Plan("watch", "gap")

# Independent schedule expectations. The learner receives only Review and a callback.
ORIGINAL = {
    "commit": CRITICAL,
    "peer": Plan("review", "peer"),
    "rollback": Plan("review", "unverified"),
    "late_peer": Plan("review", "peer"),
    "reset": Plan("review", "superseded"),
    "advance": Plan("review", "superseded"),
    "back_to_five": Plan("review", "superseded"),
    "peer_reset": Plan("review", "superseded"),
    "legacy": Plan("review", "unverified"),
    "revoked": Plan("review", "unverified"),
    "replica": Plan("review", "unverified"),
    "changed_target": Plan("review", "disputed"),
    "wrong_receipt": Plan("review", "disputed"),
    "wrong_binding": Plan("review", "disputed"),
    "inconsistent": Plan("review", "disputed"),
    "missing": Plan("review", "unverified"),
    "locked": Plan("review", "unverified"),
    "timeout": Plan("review", "unverified"),
}


@dataclass(frozen=True)
class Case:
    group: str
    name: str
    promotion: Promotion = field(repr=False)
    original: handoff_attribution_trial.Case = field(repr=False)
    review: Review = field(repr=False)
    expected: Attempt


@dataclass(frozen=True)
class Observation:
    attempt: Attempt
    calls: int
    writes: int
    final: Route
    cleared: bool


def sample(
    ticket: Ticket, slot: int, candidate: Stats | None = ERRORS, *, critical=False
) -> Sample:
    target = replace(
        ticket.change.expected, revision=ticket.change.expected.revision + 1, percent=5
    )
    return Sample(ticket.operation, target, slot, critical, BASE, candidate)


def example() -> Review:
    ticket, view = handoff_attribution_trial.example()
    return Review(ticket, view, (sample(ticket, 8, SLOW), sample(ticket, 7)))


def from_promotion(
    promotions: tuple[handoff_promotion_trial.Scenario, ...], pg: Postgres | None = None
) -> tuple[Case, ...]:
    sources = handoff_attribution_trial.from_promotion(promotions, pg)
    handoff_attribution_report.project(sources)
    return from_attribution(promotions, sources)


def from_attribution(
    promotions: tuple[handoff_promotion_trial.Scenario, ...],
    sources: tuple[handoff_attribution_trial.Case, ...],
) -> tuple[Case, ...]:
    """Build the three groups from the same verified snapshots used in the showcase."""
    (ready,) = (s.review for s in promotions if s.cohort == "control" and s.condition == "ready")
    cases = []

    def add(group, name, source, samples, plan, outcome="skipped"):
        review = Review(source.ticket, source.observed, samples)
        validate_review(review)
        cases.append(Case(group, name, ready, source, review, Attempt(plan, outcome)))

    for source in sources:
        name = source.condition
        add(
            "original",
            name,
            source,
            (sample(source.ticket, 8, None, critical=True),),
            ORIGINAL[name],
            "applied" if name == "commit" else "skipped",
        )

    (own,) = (c for c in sources if c.condition == "commit")
    a, b = sample(own.ticket, 7), sample(own.ticket, 8, SLOW)
    alert = replace(b, critical=True)
    for name, samples, plan in (
        ("empty", (), GAP),
        ("healthy", (replace(a, candidate=BASE),), WATCH),
        ("exact_limits", (a, replace(b, candidate=EDGE)), WATCH),
        ("duplicate", (a, a), WATCH),
        ("skipped_slot", (a, replace(b, slot=9)), WATCH),
        ("missing_arm", (a, replace(b, baseline=None)), GAP),
        ("reordered", (b, a, a), PAIR),
        ("first_trigger", (replace(alert, slot=9), a, b), PAIR),
        ("same_slot_trigger", (a, alert), CRITICAL),
        ("contradiction", (a, b, replace(b, critical=True)), Plan("review", "duplicate")),
        ("foreign", (alert, replace(a, operation=digest("foreign"))), Plan("review", "scope")),
        (
            "prior_revision",
            (alert, replace(a, route=replace(a.route, revision=1))),
            Plan("review", "scope"),
        ),
    ):
        add(
            "monitor",
            name,
            own,
            samples,
            plan,
            "applied" if plan in (PAIR, CRITICAL) else "skipped",
        )

    for name, outcome in (
        ("advanced", "conflict"),
        ("cycled", "conflict"),
        ("peer_restore", "conflict"),
        ("receipt_lost", "conflict"),
        ("lost_commit", "unknown"),
        ("lost_rollback", "unknown"),
    ):
        add("race", name, own, (a, b), PAIR, outcome)
    return tuple(cases)


def scenarios(pg: Postgres | None = None) -> tuple[Case, ...]:
    promotions = handoff_promotion_trial.scenarios(pg)
    handoff_promotion_report.project(promotions, pg)
    return from_promotion(promotions, pg)


def intervene(log: Journal, name: str, undo: Undo) -> None:
    """Inject a deterministic change between the resolver's decision and SQL UPDATE."""
    db = log.db
    if name == "advanced":
        db.execute(db.peer, "UPDATE {table} SET revision=revision+1,percent=25 WHERE id=1")
    elif name == "cycled":
        db.execute(db.peer, "UPDATE {table} SET revision=revision+1,percent=0 WHERE id=1")
        later = replace(undo.ticket.change, expected=db.read())
        log.switch(Ticket(digest("second transition"), later), peer=True)
    elif name == "peer_restore":
        db.execute(
            db.peer,
            "UPDATE {table} SET percent=0,generation=generation+1,revision=revision+1,"
            "approved_bundle=NULL,approved_generation=NULL,reviewer=NULL,approved_at=NULL WHERE id=1",
        )
    elif name == "receipt_lost":
        db.execute(db.peer, "DELETE FROM {table}_log WHERE operation=?", (undo.ticket.operation,))


def check(case: Case, recover: Recover, pg: Postgres | None = None) -> Observation:
    with handoff_attribution_trial.live_case(case.promotion, case.original.condition, pg) as (
        source,
        log,
    ):
        if source != case.original:
            raise ValueError("최초 전환 기록이 다릅니다.")
        calls = []
        writes = 0
        before = source.stored.current
        expected = case.expected

        def request(undo: Undo) -> Route | None:
            nonlocal writes
            calls.append(undo)
            if expected.plan.action != "restore" or calls != [Undo(source.ticket, before)]:
                raise ValueError("허용되지 않은 대상 또는 중복 복구 요청입니다.")
            intervene(log, case.name, undo)
            result = restore(log, undo, rollback=case.name == "lost_rollback")
            writes += int(result is not None)
            if case.name in ("lost_commit", "lost_rollback"):
                raise TimeoutError
            return result

        attempt = recover(case.review, request)
        observed = Observation(attempt, len(calls), writes, log.db.read(), approval_cleared(log))
    restored = replace(
        before, generation=before.generation + 1, revision=before.revision + 1, percent=0
    )
    saved = expected.outcome == "applied" or case.name == "lost_commit"
    cleared = saved or case.name == "peer_restore"
    final = {
        "advanced": replace(before, revision=3, percent=25),
        "cycled": replace(before, revision=4, percent=5),
    }.get(case.name, restored if cleared else before)
    if observed != Observation(
        expected, int(expected.plan.action == "restore"), int(saved), final, cleared
    ):
        raise ValueError(f"{case.name}의 복구 판단, 요청 횟수 또는 실제 저장 상태가 다릅니다.")
    return observed
