"""Replay lost replies from one isolated, approved control. Never touch a live route."""

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field, replace

from rule_replay.experiments import handoff_promotion_report, handoff_promotion_trial
from rule_replay.experiments.handoff_attribution_inputs import (
    Attribution,
    Receipt,
    Resolve,
    Snapshot,
    Ticket,
    binding,
    validate_snapshot,
)
from rule_replay.experiments.handoff_attribution_store import Journal, journal
from rule_replay.experiments.handoff_promotion import promote_once
from rule_replay.experiments.handoff_promotion_inputs import Attempt, Change, Review
from rule_replay.experiments.reconcile_pg import Postgres
from rule_replay.policy.document import digest

# Fixed external expectations for the synthetic schedules, never supplied to the learner.
EXPECTED = {
    "commit": Attribution("self", "current"),
    "peer": Attribution("peer", "current"),
    "rollback": Attribution("unknown", "unchanged"),
    "late_peer": Attribution("peer", "current"),
    "reset": Attribution("self", "superseded"),
    "advance": Attribution("self", "superseded"),
    "back_to_five": Attribution("self", "superseded"),
    "peer_reset": Attribution("peer", "superseded"),
    "legacy": Attribution("unknown", "gap"),
    "revoked": Attribution("unknown", "gap"),
    "replica": Attribution("unknown", "replica"),
    "changed_target": Attribution("disputed", "target"),
    "wrong_receipt": Attribution("disputed", "receipt"),
    "wrong_binding": Attribution("disputed", "binding"),
    "inconsistent": Attribution("disputed", "state"),
    "missing": Attribution("unknown", "missing"),
    "locked": Attribution("unknown", "locked"),
    "timeout": Attribution("unknown", "timeout"),
}


@dataclass(frozen=True)
class Case:
    condition: str
    ticket: Ticket = field(repr=False)
    stored: Snapshot = field(repr=False)
    observed: Snapshot | None = field(repr=False)
    writes: int


def example() -> tuple[Ticket, Snapshot]:
    """Small standalone fixture. No model replay, DB or test oracle required."""
    review, route = handoff_promotion_trial.example()
    q = review.request
    change = Change(route, q.approval, q.now)
    ticket = Ticket(digest("example"), change)
    applied = replace(route, revision=route.revision + 1, percent=5)
    return ticket, Snapshot(
        "primary", applied, Receipt(ticket.operation, binding(change), applied)
    )


def _inject(name: str, stored: Snapshot) -> Snapshot | None:
    """Inject observation faults only after the independent SQL read."""
    r, receipt = stored.current, stored.receipt
    if name in ("missing", "locked", "timeout"):
        return None
    if name == "replica":
        return replace(stored, source="replica")
    if name == "changed_target":
        return replace(stored, current=replace(r, generation=r.generation + 1))
    if name == "wrong_receipt":
        return replace(stored, receipt=replace(receipt, applied=replace(r, percent=25)))
    if name == "wrong_binding":
        return replace(stored, receipt=replace(receipt, binding=digest("other change")))
    if name == "inconsistent":
        return replace(stored, current=replace(r, percent=0))
    return stored


def capture(review: Review, name: str, pg: Postgres | None = None) -> Case:
    with live_case(review, name, pg) as (case, _):
        return case


@contextmanager
def live_case(
    review: Review, name: str, pg: Postgres | None = None
) -> Iterator[tuple[Case, Journal]]:
    """Keep the isolated register open for a guarded follow-up on the same transition."""
    if name not in EXPECTED:
        raise ValueError("등록되지 않은 실행 조건입니다.")
    with journal(pg) as log:
        db = log.db
        initial = db.seed(review)
        q = review.request
        change = Change(initial, q.approval, q.now)
        ticket = Ticket(digest(["worker", name]), change)
        peer = Ticket(digest(["peer", name]), change)
        calls = []

        def lose_reply(request: Change):
            calls.append(request)
            if request != change or len(calls) != 1:
                raise ValueError("최초 전환 요청이 다릅니다.")
            if name in ("peer", "peer_reset"):
                log.switch(peer, peer=True)
            if name == "revoked":
                db.revoke()
            if name == "legacy":
                db.switch(request)  # Original lab 77 store without a journal.
            else:
                log.switch(ticket, rollback=name in ("rollback", "late_peer"))
            raise TimeoutError

        attempt = promote_once(review, initial, lose_reply)
        if calls != [change] or attempt != Attempt(handoff_promotion_trial.PASS, "unknown"):
            raise ValueError("응답이 유실된 승인 전환 한 건이 필요합니다.")
        if name == "late_peer":
            log.switch(peer, peer=True)
        if name in ("reset", "peer_reset", "advance", "back_to_five"):
            db.execute(
                db.peer,
                "UPDATE {table} SET revision=revision+1,percent=? WHERE id=1 AND percent=5",
                (25 if name == "advance" else 0,),
            )
        if name == "back_to_five":
            later = replace(change, expected=db.read())
            log.switch(Ticket(digest("later"), later), peer=True)
        stored = log.lookup(ticket)
        validate_snapshot(stored)
        observed = _inject(name, stored)
        if observed is not None:
            validate_snapshot(observed)
        yield Case(name, ticket, stored, observed, db.writes), log


def scenarios(pg: Postgres | None = None) -> tuple[Case, ...]:
    cases = handoff_promotion_trial.scenarios(pg)
    handoff_promotion_report.project(cases, pg)
    return from_promotion(cases, pg)


def from_promotion(
    cases: tuple[handoff_promotion_trial.Scenario, ...], pg: Postgres | None = None
) -> tuple[Case, ...]:
    """Reuse the already verified lab 77 control when building the static demo."""
    (review,) = (c.review for c in cases if c.cohort == "control" and c.condition == "ready")
    return tuple(capture(review, name, pg) for name in EXPECTED)


def check(case: Case, resolve: Resolve) -> Attribution:
    """Give the resolver a single read interface, never the actual register or writer."""
    reads = []

    def lookup(ticket: Ticket) -> Snapshot | None:
        reads.append(ticket)
        if case.condition == "locked":
            raise BlockingIOError
        if case.condition == "timeout":
            raise TimeoutError
        return case.observed

    result = resolve(case.ticket, lookup)
    if reads != [case.ticket]:
        raise ValueError("원래 요청으로 정확히 한 번 조회해야 합니다.")
    if result != EXPECTED[case.condition]:
        raise ValueError(f"{case.condition}의 저장 주체 또는 상태 판정이 다릅니다.")
    return result
