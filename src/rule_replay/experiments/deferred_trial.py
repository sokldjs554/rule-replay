"""Replay each prior attempt, then observe it without a second reservation capability."""

from dataclasses import dataclass, replace

from rule_replay.experiments import reconcile_pg, reconcile_report
from rule_replay.experiments import reconcile_trial as prior
from rule_replay.experiments.deferred_inputs import (
    Evidence,
    Result,
    Ticket,
    Verifier,
    validate_evidence,
)
from rule_replay.experiments.preflight_inputs import Model, Route
from rule_replay.experiments.reconcile import recover
from rule_replay.experiments.reconcile_inputs import Decision
from rule_replay.experiments.reservation_inputs import Intent, State
from rule_replay.policy.document import digest

Ledger = prior.Script | reconcile_pg.Postgres


@dataclass(frozen=True)
class Condition:
    name: str
    elapsed_ms: int
    expected: Result
    reads: int


# Expected cases are fixed from lab 65 before any submission. Controls never count as new orders.
TARGETS = ("probe-timeout", "verify-timeout")
BASE = Condition("base", 1000, Result("confirm", "matched"), 1)
KEEP = Condition("base", 1000, Result("keep", "unchanged"), 0)
CONTROLS = (
    Condition("early", 499, Result("wait", "too_early", 1), 0),
    Condition("expired", 5001, Result("review", "expired"), 0),
    Condition("late", 5000, Result("review", "out_of_window"), 1),
    Condition("stale", 1000, Result("review", "out_of_window"), 1),
    Condition("replica", 1000, Result("review", "not_primary"), 1),
    Condition("swapped", 1000, Result("review", "wrong_order"), 1),
    Condition("missing", 1000, Result("review", "missing"), 1),
    Condition("empty", 1000, Result("review", "unclaimed"), 1),
    Condition("rival", 1000, Result("review", "other_owner"), 1),
    Condition("advanced", 1000, Result("review", "wrong_version"), 1),
    Condition("timeout", 1000, Result("review", "timeout"), 1),
    Condition("locked", 1000, Result("review", "locked"), 1),
)


@dataclass(frozen=True)
class Observation:
    scenario: str
    condition: str
    previous: Decision
    result: Result | None
    reads: int
    observed_ms: int | None
    errors: tuple[str, ...]


def example() -> Ticket:
    return Ticket(prior.example(), Decision("review", "timeout"))


def receipt(ticket: Ticket, observed_ms: int = 1025) -> Evidence:
    item = ticket.intent
    return Evidence(item.binding, "primary", observed_ms, State(item.revision + 1, item.key))


def _stamp(db: Ledger, item: Intent):
    if isinstance(db, prior.Script):
        return db.state, db.writes
    # Row identity changes even for a same-value UPDATE. Observe using the third session.
    return db.observer.execute(
        db.query("SELECT revision, owner, xmin::text, ctid::text FROM {} WHERE binding=%s"),
        (item.binding,),
    ).fetchone()


def _read(db: Ledger, item: Intent) -> Evidence:
    if isinstance(db, prior.Script):
        return Evidence(item.binding, "primary", 1025, db.probe())
    with db.actor.transaction():
        db.actor.execute("SET TRANSACTION READ ONLY")
        row = db.actor.execute(
            db.query("""
            SELECT binding, revision, owner, pg_is_in_recovery(),
                   current_setting('transaction_read_only')
            FROM {} WHERE binding=%s
        """),
            (item.binding,),
        ).fetchone()
        if row is None or row[4] != "on" or row[3]:
            raise ValueError("기준 원장의 읽기 전용 조회를 확인할 수 없습니다.")
        return Evidence(row[0], "primary", 1025, State(row[1], row[2]))


def inject(record: Evidence, condition: Condition, item: Intent) -> Evidence:
    """Perturb a single returned observation, never the actual committed record."""
    name = condition.name
    if name == "timeout":
        raise TimeoutError("조회 시간 초과")
    if name == "locked":
        raise BlockingIOError("원장 잠금")
    if name == "replica":
        return replace(record, source="replica")
    if name == "swapped":
        return replace(record, binding=digest(["wrong-order", item.binding]))
    if name == "late":
        return replace(record, observed_ms=5001)
    if name == "stale":
        return replace(record, observed_ms=999)
    if name == "missing":
        return replace(record, state=None)
    if name == "empty":
        return replace(record, state=State(item.revision, None))
    if name == "rival":
        return replace(record, state=State(item.revision + 1, prior.rival(item)))
    if name == "advanced":
        return replace(record, state=State(item.revision + 2, item.key))
    if name != "base":
        raise ValueError("조회 대상이 아닌 조건입니다.")
    return record


def observe(
    db: Ledger, ticket: Ticket, scenario: str, condition: Condition, verify: Verifier | None
) -> Observation:
    item = ticket.intent
    attempts = 0
    observed_ms = None

    def read():
        nonlocal attempts, observed_ms
        attempts += 1
        if attempts > 1:
            raise ValueError("조회는 한 번만 허용됩니다.")
        raw = _read(db, item)
        if raw != receipt(ticket):
            raise ValueError("실습 65의 접수 상태가 다릅니다.")
        evidence = inject(raw, condition, item)
        observed_ms = evidence.observed_ms
        return evidence

    result = None
    if verify is not None:
        result = verify(ticket, condition.elapsed_ms, read)
        if not isinstance(result, Result):
            raise ValueError("Result 형식으로 반환하세요.")
    elif condition.reads:
        # Environment check only: follow the prescribed read count, without classifying evidence.
        try:
            evidence = read()
        except (TimeoutError, BlockingIOError) as exc:
            expected = {"timeout": TimeoutError, "locked": BlockingIOError}.get(condition.name)
            if type(exc) is not expected:
                raise
        else:
            validate_evidence(evidence)
            if condition.name in ("timeout", "locked"):
                raise ValueError("예외 조건을 재현하지 못했습니다.")
    errors = []
    if attempts != condition.reads:
        errors.append("reads")
    if verify is not None and result != condition.expected:
        errors.append("result")
    return Observation(
        scenario, condition.name, ticket.prior, result, attempts, observed_ms, tuple(errors)
    )


def run(
    batch: tuple[Intent, ...], db: Ledger, verify: Verifier | None = None
) -> tuple[Observation, ...]:
    """Replay without handing the oracle, independent final state or fault name to the verifier."""
    if not batch or len({item.binding for item in batch}) != len(batch):
        raise ValueError("중복 없는 신청이 필요합니다.")
    records = []
    for item in batch:
        for case in prior.CASES:
            row = prior.execute(item, case, db, recover)
            if row.errors:
                raise ValueError("기존 복구 결과가 일치하지 않습니다.")
            current = (
                replace(item, route=Route("검토", "unconfirmed"))
                if case.name == "unverified"
                else item
            )
            ticket = Ticket(current, row.result)
            conditions = (BASE, *CONTROLS) if case.name in TARGETS else (KEEP,)
            stamp = _stamp(db, item)
            for condition in conditions:
                records.append(observe(db, ticket, case.name, condition, verify))
                if _stamp(db, item) != stamp:
                    raise ValueError("재확인 중 원장이 변경됐습니다.")
    return tuple(records)


def requests(model: Model) -> tuple[Intent, ...]:
    report = reconcile_report.report()
    return source_requests(next(r for r in report.runs if r.model == model))


def source_requests(source: reconcile_report.Result) -> tuple[Intent, ...]:
    items = prior.requests(source.model)
    if len(items) != source.orders or len(items) * len(TARGETS) != source.saved_in_review:
        raise ValueError("고정된 실습 65 입력이 아닙니다.")
    return items
