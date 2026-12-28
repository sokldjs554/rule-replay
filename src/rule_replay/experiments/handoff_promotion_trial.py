"""Replay lab 76 unchanged and separate it from synthetic approval and race controls."""

from dataclasses import dataclass, field, replace

from rule_replay.experiments import handoff_cutoff_report, handoff_cutoff_trial
from rule_replay.experiments.handoff_cutoff_inputs import Pair, Scan
from rule_replay.experiments.handoff_finalize_inputs import Guard
from rule_replay.experiments.handoff_inputs import Notice, ticket_for
from rule_replay.experiments.handoff_promotion_inputs import (
    Attempt,
    Change,
    Evidence,
    Promote,
    Review,
    Route,
    bind,
    validate_change,
)
from rule_replay.experiments.handoff_promotion_store import register
from rule_replay.experiments.handoff_snapshot_inputs import Head
from rule_replay.experiments.handoff_trial import example as event_example
from rule_replay.experiments.reconcile_pg import Postgres
from rule_replay.experiments.reconcile_trial import snapshot
from rule_replay.experiments.triage_inputs import Proof
from rule_replay.release.gate import Approval, Decision, Request

NOW = 200_000
PASS = Decision("pass", ())


@dataclass(frozen=True)
class Scenario:
    cohort: str
    condition: str
    review: Review = field(repr=False)
    expected: Attempt
    calls: int = 0
    writes: int = 0
    revision: int = 1
    percent: int = 0


@dataclass(frozen=True)
class Observation:
    attempt: Attempt
    calls: int
    writes: int
    final: Route


def approved(e: Evidence) -> Review:
    """Positive control only. Policy, sampling, confidence and approval are artificial."""
    q = Request("", 1, "author", NOW, None, "ok", "ok", "ok", "ok", "ok", True, True, True, 0.0)
    review = bind(e, q)
    a = Approval(review.request.bundle, 1, "reviewer", NOW - 1)
    return Review(e, replace(review.request, approval=a))


def example() -> tuple[Review, Route]:
    """One closed synthetic case, valid on [4, 8] and reviewed at 6."""
    event = event_example()
    item, ticket = event.intent, ticket_for(event)
    g = Guard(ticket, 3, item.binding, item.key, item.revision + 1)
    h = Head(1, Notice(ticket, "recorded"), 3, 3)
    p = Proof(item.binding, "primary", snapshot(item, "commit"))
    pair = Pair(ticket.incident, Scan(1, h, 3, p), Scan(11, h, 9, p))
    review = approved(Evidence((ticket.incident,), (g,), (pair,), 6))
    return review, Route(review.request.bundle, 1, 1, 0)


def controls(e: Evidence) -> tuple[Scenario, ...]:
    ready = approved(e)
    request = ready.request
    a = request.approval
    shifted = replace(e, cutoff=46)
    current = approved(shifted)

    def case(name, review, decision):
        return Scenario("control", name, review, Attempt(decision, "denied"))

    def change(**kwargs):
        return Review(e, replace(request, **kwargs))

    def race(name, outcome, writes, revision, percent):
        return Scenario(
            "control", name, ready, Attempt(PASS, outcome), 1, writes, revision, percent
        )

    return (
        case("no_approval", change(approval=None), Decision("hold", ("approval",))),
        case(
            "self",
            change(approval=replace(a, reviewer=request.author)),
            Decision("block", ("reviewer",)),
        ),
        case("new_generation", change(generation=2), Decision("block", ("generation",))),
        case("expired", change(now=a.approved_at + 86400), Decision("expired", ("expired",))),
        case(
            "old_bundle",
            bind(shifted, request),
            Decision("block", ("false_completion", "incomplete", "bundle")),
        ),
        case("outside", current, Decision("block", ("false_completion", "incomplete"))),
        race("ready", "applied", 1, 2, 5),
        race("revoked", "conflict", 0, 2, 0),
        race("deadline", "conflict", 0, 1, 0),
        race("peer", "conflict", 0, 2, 5),
        race("lost_commit", "unknown", 1, 2, 5),
        race("lost_rollback", "unknown", 0, 1, 0),
    )


def from_cutoff(run: handoff_cutoff_trial.Trial) -> tuple[Scenario, ...]:
    report = handoff_cutoff_report.project(run)
    cases = []
    for group in report.groups:
        schedule = run.schedules[group.condition]
        for source, view in zip(run.sources, group.reviews, strict=True):
            keys = set(source.roster)
            evidence = Evidence(
                source.roster,
                tuple(g for g in run.guards if g.ticket.incident in keys),
                tuple(r for r in schedule.rows if r.incident in keys),
                schedule.cutoff,
            )
            a = source.assessment
            # The other checks are fixed. Pending handoffs are assessed by the learner.
            request = Request(
                "",
                1,
                "replay",
                NOW,
                None,
                a.required_change,
                source.forbidden_write,
                source.privacy,
                a.false_completion,
                a.known_critical,
                True,
                False,
                False,
                None,
            )
            cases.append(
                Scenario(
                    source.model,
                    group.condition,
                    bind(evidence, request),
                    Attempt(view.decision, "denied"),
                )
            )
    stable = run.schedules["stable"]
    isolated = Evidence(
        tuple(g.ticket.incident for g in run.guards), run.guards, stable.rows, stable.cutoff
    )
    return (*cases, *controls(isolated))


def scenarios(pg: Postgres | None = None) -> tuple[Scenario, ...]:
    return from_cutoff(handoff_cutoff_trial.replay("postgres" if pg else "sqlite", pg))


def check(case: Scenario, promote: Promote, pg: Postgres | None = None) -> Observation:
    q = case.review.request
    with register(pg) as db:
        initial = db.seed(case.review)
        calls = []

        def switch(change: Change):
            calls.append(change)
            validate_change(change)
            if len(calls) != 1 or not case.calls or change != Change(initial, q.approval, q.now):
                raise ValueError("전환 호출 여부, 횟수 또는 승인 내용이 다릅니다.")
            mode = case.condition
            if mode == "revoked":
                db.revoke()
            elif mode == "deadline":
                db.advance_clock(86399)
            elif mode == "peer":
                db.switch(change, peer=True)
            result = db.switch(change, rollback=mode == "lost_rollback")
            if mode in ("lost_commit", "lost_rollback"):
                raise TimeoutError
            return result

        attempt = promote(case.review, initial, switch)
        observed = Observation(attempt, len(calls), db.writes, db.read())
    expected = Observation(
        case.expected,
        case.calls,
        case.writes,
        replace(initial, revision=case.revision, percent=case.percent),
    )
    if observed != expected:
        raise ValueError(
            f"{case.cohort} {case.condition} 판정, 전환 요청 또는 저장 상태가 다릅니다."
        )
    return observed
