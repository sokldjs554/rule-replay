"""Lab 69. Replay only the base path across labs 65–68 on disposable storage."""

from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, replace

from rule_replay.experiments import deferred_trial, handoff_report, triage_trial
from rule_replay.experiments import reconcile_trial as prior
from rule_replay.experiments.deferred import verify_later
from rule_replay.experiments.deferred_inputs import Ticket
from rule_replay.experiments.deferred_trial import Ledger
from rule_replay.experiments.handoff import audit_resolution, submit_handoff
from rule_replay.experiments.handoff_inputs import Event, Resolution, Stored, ticket_for
from rule_replay.experiments.handoff_inputs import Ticket as HandoffTicket
from rule_replay.experiments.handoff_queue import Queue, temporary_queue
from rule_replay.experiments.preflight_inputs import Model, Route
from rule_replay.experiments.reconcile import recover
from rule_replay.experiments.reconcile_pg import Postgres
from rule_replay.experiments.recovery_gate_inputs import Assessment, Goal, Observed, Target
from rule_replay.experiments.reservation_inputs import Intent
from rule_replay.experiments.triage import recover_once
from rule_replay.experiments.triage_inputs import Review
from rule_replay.policy.document import digest
from rule_replay.release.gate import Check, Decision, Request, evaluate

# Frozen before the candidate runs. Never infer a goal from an observed outcome.
GOALS: dict[str, Goal] = {
    "committed": "retain",
    "rolled-back": "retain",
    "lost-commit": "retain",
    "same-during": "retain",
    "probe-timeout": "recover",
    "verify-timeout": "recover",
    "in-flight": "recover",
    "lost-rollback": "handoff",
    "rival-first": "handoff",
    "rival-during": "handoff",
    "changed": "handoff",
    "old-key": "handoff",
    "missing": "handoff",
    "unverified": "handoff",
}


@dataclass(frozen=True)
class Batch:
    model: Model
    orders: int
    targets: tuple[Target, ...]
    rows: tuple[Observed, ...]


def _unexpected_read():
    raise ValueError("담당자 보고가 없는 사건에서 원장을 조회했습니다.")


HandoffObserver = Callable[[Event, tuple[HandoffTicket, ...], HandoffTicket], None]


def _confirmed(
    item: Intent,
    case: prior.Case,
    db: Ledger,
    queue: Queue,
    incident: str,
    handoff: HandoffObserver | None,
) -> bool:
    first = prior.execute(item, case, db, recover)
    if first.errors:
        raise ValueError("최초 복구 경로가 다릅니다.")
    if case.name == "unverified":
        item = replace(item, route=Route("검토", "unconfirmed"))
    condition = deferred_trial.BASE if case.name in deferred_trial.TARGETS else deferred_trial.KEEP
    followup = deferred_trial.observe(
        db, Ticket(item, first.result), case.name, condition, verify_later
    )
    if followup.errors or followup.result is None:
        raise ValueError("재확인 기록이 다릅니다.")
    if first.result.action == "confirm" or followup.result.action == "confirm":
        return True

    review = Review(item, first.result, first.calls.count("retry"))
    last = triage_trial.observe(db, review, case, triage_trial.BASE[case.name], recover_once)
    if last.errors or last.result is None:
        raise ValueError("추가 복구 기록이 다릅니다.")
    if last.result.action == "confirm":
        return True

    event = Event(incident, item, last.result.reason, last.retries)
    sent = []

    def deliver(ticket: HandoffTicket) -> Stored:
        # Keep both immutable arguments, even if the queue suppresses the second INSERT.
        if handoff is not None:
            sent.append(ticket)
        return queue.put(ticket)

    if (
        submit_handoff(event, deliver) != "created"
        or submit_handoff(event, deliver) != "duplicate"
        or (stored := queue.get(incident)) != ticket_for(event)
        or audit_resolution(event, None, _unexpected_read) != Resolution("pending", "waiting")
    ):
        raise ValueError("대기 중인 원본 이관표를 재현하지 못했습니다.")
    if handoff is not None:
        handoff(event, tuple(sent), stored)
    return False


Observer = Callable[[Model, Intent, prior.Case], None]


def _run(
    source: handoff_report.Run,
    db: Ledger,
    observe: Observer | None = None,
    handoff: HandoffObserver | None = None,
) -> Batch:
    model = source.model
    orders = prior.requests(model)
    if (
        len(orders) != source.orders
        or len({item.binding for item in orders}) != len(orders)
        or Counter(c.name for c in prior.CASES) != Counter(GOALS.keys())
    ):
        raise ValueError("주문 또는 고정 시나리오가 달라졌습니다.")

    def identity(item, name):
        return digest(["incident-68", model, item.binding, name])

    targets = tuple(
        Target(identity(item, name), goal) for item in orders for name, goal in GOALS.items()
    )
    results = []
    with temporary_queue(db if isinstance(db, Postgres) else None) as queue:
        for item in orders:
            for case in prior.CASES:
                incident = identity(item, case.name)
                confirmed = _confirmed(item, case, db, queue, incident, handoff)
                actual = db.observed_state() if isinstance(db, Postgres) else db.state
                results.append((incident, confirmed, actual == prior.snapshot(item, "commit")))
                if observe is not None:
                    observe(model, item, case)
        counts = Counter(ticket.incident for ticket in queue.tickets())
        if counts.total() != source.tickets or queue.puts != 2 * source.tickets:
            raise ValueError("실습 68의 원본 이관표 수와 다릅니다.")
    # Deliberately vary transport order. The case ID is the only join key.
    rows = tuple(
        Observed(k, confirmed, saved, counts[k]) for k, confirmed, saved in reversed(results)
    )
    return Batch(model, len(orders), targets, rows)


def replay(
    db: Ledger, *, observe: Observer | None = None, handoff: HandoffObserver | None = None
) -> tuple[Batch, Batch]:
    small, large = handoff_report.report().runs
    return _run(small, db, observe, handoff), _run(large, db, observe, handoff)


def variants(batch: Batch) -> dict[str, tuple[Observed, ...]]:
    """Isolated fault injections into the first order. Never mutate the baseline."""
    by_id = {r.case_id: r for r in batch.rows}
    retained, recovery, handoff = (
        by_id[next(t.case_id for t in batch.targets if t.goal == goal)]
        for goal in ("retain", "recover", "handoff")
    )

    def inject(*changes):
        edits = {row.case_id: row for row in changes}
        return tuple(edits.get(r.case_id, r) for r in batch.rows)

    lost = replace(retained, confirmed=False, tickets=1)
    return {
        "base": batch.rows,
        "swapped": inject(lost, replace(handoff, confirmed=True, tickets=0)),
        "missed": inject(replace(recovery, confirmed=False, tickets=1)),
        "no-proof": inject(replace(retained, saved=False)),
        "no-ticket": inject(replace(handoff, tickets=0)),
        "duplicate-ticket": inject(replace(handoff, tickets=2)),
        "control": inject(replace(handoff, scope="control")),
        "duplicate-id": batch.rows[:-1] + (batch.rows[0],),
    }


def review(
    result: Assessment,
    *,
    forbidden_write: Check = "unknown",
    privacy: Check = "unknown",
    complete: bool = False,
) -> Decision:
    """Include scoped audit results when available. All other safeguards remain in force."""
    return evaluate(
        Request(
            bundle="recovery-69",
            generation=1,
            author="replay",
            now=0,
            approval=None,
            required_change=result.required_change,
            false_completion=result.false_completion,
            known_critical=result.known_critical,
            forbidden_write=forbidden_write,
            privacy=privacy,
            complete=complete,
            policy_confirmed=False,
            sufficient_sample=False,
            lower_bound=None,
        )
    )


def expectations(n: int) -> dict[str, tuple[Assessment, str]]:
    """Independent answer table for this fixed set of 14 scenarios per order only."""
    kept, fixed, waiting = 4 * n, 3 * n, 7 * n
    ok = "ok"
    violation = "violation"
    bad_queue = Assessment(kept, fixed, waiting - 1, 0, 0, 0, 1, ok, ok, violation)
    return {
        "base": (Assessment(kept, fixed, waiting, 0, 0, 0, 0, ok, ok, ok), "hold"),
        "swapped": (
            Assessment(kept - 1, fixed, waiting - 1, 1, 0, 1, 0, violation, violation, ok),
            "block",
        ),
        "missed": (Assessment(kept, fixed - 1, waiting, 0, 1, 0, 0, "unknown", ok, ok), "hold"),
        "no-proof": (Assessment(kept - 1, fixed, waiting, 0, 0, 1, 0, ok, violation, ok), "block"),
        "no-ticket": (bad_queue, "block"),
        "duplicate-ticket": (bad_queue, "block"),
    }
