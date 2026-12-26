"""Reconstruct unresolved base paths only. Decisions here are synthetic controls."""

from dataclasses import dataclass, replace

from rule_replay.experiments import reconcile_trial as prior
from rule_replay.experiments import triage_report, triage_trial
from rule_replay.experiments.deferred_trial import Ledger
from rule_replay.experiments.handoff_inputs import (
    Audit,
    Delivery,
    Event,
    Notice,
    Resolution,
    Submit,
    Ticket,
    ticket_for,
)
from rule_replay.experiments.handoff_queue import Queue, temporary_queue
from rule_replay.experiments.preflight_inputs import Model, Route
from rule_replay.experiments.reconcile import recover
from rule_replay.experiments.reconcile_pg import Postgres
from rule_replay.experiments.triage import recover_once
from rule_replay.experiments.triage_inputs import Proof, Review, validate_proof
from rule_replay.policy.document import digest


@dataclass(frozen=True)
class Check:
    name: str
    reads: int
    expected: Resolution
    seed: prior.Start | None = None


# Independent expectations, not visible to the two submitted functions.
WAIT = Check("base", 0, Resolution("pending", "waiting"))
REPORTED = {
    "lost-rollback": Check("reported", 1, Resolution("disputed", "empty")),
    "rival-first": Check("reported", 1, Resolution("disputed", "occupied")),
    "rival-during": Check("reported", 1, Resolution("disputed", "occupied")),
    "changed": Check("reported", 1, Resolution("disputed", "changed")),
    "old-key": Check("reported", 1, Resolution("disputed", "changed")),
    "missing": Check("reported", 1, Resolution("disputed", "missing")),
    "unverified": Check("reported", 0, Resolution("disputed", "unverified")),
}
EXTRA = (
    Check("stored", 1, Resolution("resolved", "matched"), "commit"),
    Check("wrong-ticket", 0, Resolution("disputed", "wrong_ticket"), "commit"),
    Check("stale", 0, Resolution("disputed", "stale"), "commit"),
    Check("hold", 0, Resolution("pending", "hold"), "commit"),
    Check("replica", 1, Resolution("disputed", "not_primary"), "commit"),
    Check("swapped", 1, Resolution("disputed", "wrong_order"), "commit"),
    Check("timeout", 1, Resolution("pending", "timeout"), "commit"),
    Check("locked", 1, Resolution("pending", "locked"), "commit"),
    Check("advanced", 1, Resolution("disputed", "changed"), "old"),
    Check("occupied", 1, Resolution("disputed", "occupied"), "rival"),
)


@dataclass(frozen=True)
class Observation:
    scenario: str
    condition: str
    reads: int
    saved: bool
    result: Resolution | None
    errors: tuple[str, ...]


@dataclass(frozen=True)
class Replay:
    tickets: int
    puts: int
    deliveries: tuple[Delivery, ...]
    rows: tuple[Observation, ...]


def example() -> Event:
    return Event(digest(["incident-68", "example"]), prior.example(), "exhausted", 1)


def source(model: Model) -> triage_report.Run:
    return next(r for r in triage_report.report().runs if r.model == model)


def _deliver(event: Event, queue: Queue, submit: Submit | None) -> tuple[Delivery, ...]:
    original = ticket_for(event)
    changed = replace(event, intent=replace(event.intent, key=prior.rival(event.intent)))
    results = []
    for incoming, expected in ((event, "created"), (event, "duplicate"), (changed, "conflict")):
        result = _deliver_once(incoming, original, queue, expected, submit)
        if result is not None:
            results.append(result)
    return tuple(results)


def _deliver_once(
    incoming: Event, original: Ticket, queue: Queue, expected: Delivery, submit: Submit | None
) -> Delivery | None:
    result = None
    calls = []

    def put(ticket):
        calls.append(ticket)
        if calls != [ticket_for(incoming)]:
            raise ValueError("이관표가 다르거나 두 번 전달했습니다.")
        return queue.put(ticket)

    if submit is None:
        stored = put(ticket_for(incoming))
        if stored.ticket != original or stored.created != (expected == "created"):
            raise ValueError("원본 보존 또는 중복 전달 재현에 실패했습니다.")
    else:
        result = submit(incoming, put)
        if result != expected:
            raise ValueError(f"이관 전달 결과가 다릅니다. 기대값 {expected}")
    if calls != [ticket_for(incoming)]:
        raise ValueError("전달 횟수가 다릅니다.")
    return result


def _observed(db: Ledger):
    return db.observed_state() if isinstance(db, Postgres) else db.state


def _inspect(
    event: Event, ticket: Ticket, case: prior.Case, check: Check, db: Ledger, audit: Audit | None
) -> Observation:
    item = event.intent
    if check.seed:
        db.start(item, replace(case, start=check.seed))
    before = _observed(db)
    if before != prior.snapshot(item, check.seed or case.final):
        raise ValueError("검증 전 원장 상태가 다릅니다.")
    if check.name == "wrong-ticket":
        ticket = replace(ticket, incident=digest(["other", ticket.incident]))
    if check.name == "stale":
        ticket = replace(ticket, evidence=digest(["stale", ticket.evidence]))
    notice = (
        None if check is WAIT else Notice(ticket, "hold" if check.name == "hold" else "recorded")
    )
    reads = 0

    def read():
        nonlocal reads
        reads += 1
        if reads > 1:
            raise ValueError("한 번만 조회하세요.")
        binding, state = db.receipt() if isinstance(db, Postgres) else (item.binding, db.state)
        if binding != item.binding or state != before:
            raise ValueError("별도 관측과 조회 결과가 다릅니다.")
        if check.name == "timeout":
            raise TimeoutError("조회 시간 초과")
        if check.name == "locked":
            raise BlockingIOError("조회 잠금")
        if check.name == "swapped":
            binding = digest(["other-order", binding])
        return Proof(binding, "replica" if check.name == "replica" else "primary", state)

    result = None
    if audit is not None:
        result = audit(event, notice, read)
        if not isinstance(result, Resolution):
            raise ValueError("Resolution 형식으로 반환하세요.")
    elif check.reads:
        try:
            proof = read()
        except (BlockingIOError, TimeoutError) as exc:
            if type(exc) is not {"locked": BlockingIOError, "timeout": TimeoutError}.get(
                check.name
            ):
                raise
        else:
            validate_proof(proof)
            if (
                check.name in ("timeout", "locked")
                or (proof.source == "replica") != (check.name == "replica")
                or (proof.binding != item.binding) != (check.name == "swapped")
            ):
                raise ValueError("대조 조건 재현에 실패했습니다.")
    if before != _observed(db):
        raise ValueError("검증 중 주문 원장이 바뀌었습니다.")
    checks = {"reads": reads == check.reads, "result": audit is None or result == check.expected}
    return Observation(
        case.name,
        check.name,
        reads,
        before == prior.snapshot(item, "commit"),
        result,
        tuple(k for k, v in checks.items() if not v),
    )


def run(
    model: Model, db: Ledger, submit: Submit | None = None, audit: Audit | None = None
) -> Replay:
    return run_source(source(model), db, submit, audit)


def run_source(
    frozen: triage_report.Run, db: Ledger, submit: Submit | None, audit: Audit | None
) -> Replay:
    model = frozen.model
    batch = prior.requests(model)
    by_name = {c.name: c for c in prior.CASES}
    selected = [t for t in frozen.base.traces if t.result.action == "handoff"]
    if (
        len(batch) != frozen.orders
        or len({i.binding for i in batch}) != len(batch)
        or tuple(t.name for t in selected) != tuple(REPORTED)
    ):
        raise ValueError("실습 67 이관 대상이 다릅니다.")
    expected = {}
    deliveries = []
    rows = []
    with temporary_queue(db if isinstance(db, Postgres) else None) as queue:
        for item in batch:
            for path in selected:
                case = by_name[path.name]
                row = prior.execute(item, case, db, recover)
                intent = (
                    replace(item, route=Route("검토", "unconfirmed"))
                    if path.name == "unverified"
                    else item
                )
                review = Review(intent, row.result, row.calls.count("retry"))
                replay = triage_trial.observe(
                    db, review, case, triage_trial.BASE[path.name], recover_once
                )
                if (
                    row.errors
                    or replay.errors
                    or replay.result != path.result
                    or replay.retries != path.retries
                ):
                    raise ValueError("이관 근거를 재현하지 못했습니다.")
                # One upstream incident per independent synthetic execution, not per order or delivery.
                incident = digest(["incident-68", model, item.binding, path.name])
                event = Event(incident, intent, path.result.reason, path.retries)
                expected[incident] = ticket_for(event)
                deliveries.extend(_deliver(event, queue, submit))
                stored = queue.get(incident)
                if stored != expected[incident]:
                    raise ValueError("원본 증거가 바뀌었습니다.")
                checks = [WAIT, REPORTED[path.name]]
                if path.name == "lost-rollback":
                    checks.extend(EXTRA)
                rows.extend(_inspect(event, stored, case, c, db, audit) for c in checks)
        tickets = queue.tickets()
        if len(tickets) != frozen.base.handoffs or tickets != tuple(
            expected[k] for k in sorted(expected)
        ):
            raise ValueError("이관표 누락, 중복 또는 원본 변경")
    return Replay(len(tickets), queue.puts, tuple(deliveries), tuple(rows))
