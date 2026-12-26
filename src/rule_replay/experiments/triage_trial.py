"""Replay only lab 66's outstanding base reviews, with a separate guarded-claim oracle."""

from dataclasses import dataclass, replace

from rule_replay.experiments import deferred_report, deferred_trial
from rule_replay.experiments import reconcile_trial as prior
from rule_replay.experiments.deferred import verify_later
from rule_replay.experiments.deferred_inputs import Result, Ticket
from rule_replay.experiments.deferred_trial import Ledger
from rule_replay.experiments.preflight_inputs import Model, Route
from rule_replay.experiments.reconcile import recover
from rule_replay.experiments.reconcile_inputs import Decision
from rule_replay.experiments.reservation_inputs import Intent, State
from rule_replay.experiments.triage_inputs import (
    Outcome,
    Proof,
    Resolver,
    Review,
    validate_proof,
    validate_review,
)
from rule_replay.policy.document import digest


@dataclass(frozen=True)
class Schedule:
    name: str
    start: prior.Start
    calls: tuple[str, ...]
    expected: Outcome
    final: prior.Start
    writes: int


BOTH = ("claim", "read")
MATCH = Outcome("confirm", "matched")
# Fixed cases. Never pass these records, observer state or scenario names to the submission.
LOCK = Schedule("base", "rollback", BOTH, MATCH, "commit", 1)
BASE = {
    "lost-rollback": Schedule(
        "base", "rollback", (), Outcome("handoff", "exhausted"), "rollback", 0
    ),
    "in-flight": LOCK,
    "rival-first": Schedule("base", "rival", (), Outcome("handoff", "occupied"), "rival", 0),
    "rival-during": Schedule("base", "rival", (), Outcome("handoff", "occupied"), "rival", 0),
    "changed": Schedule("base", "advanced", (), Outcome("handoff", "changed"), "advanced", 0),
    "old-key": Schedule("base", "old", (), Outcome("handoff", "changed"), "old", 0),
    "missing": Schedule("base", "missing", (), Outcome("handoff", "missing"), "missing", 0),
    "unverified": Schedule(
        "base", "rollback", (), Outcome("handoff", "unverified"), "rollback", 0
    ),
}
CONTROLS = (
    Schedule("held", "pending", ("claim",), Outcome("handoff", "locked"), "rollback", 0),
    Schedule("same", "commit", BOTH, MATCH, "commit", 0),
    Schedule("rival", "rival", BOTH, Outcome("handoff", "occupied"), "rival", 0),
    Schedule("advanced", "advanced", BOTH, Outcome("handoff", "changed"), "advanced", 0),
    Schedule("old-key", "old", BOTH, Outcome("handoff", "changed"), "old", 0),
    Schedule("missing", "missing", BOTH, Outcome("handoff", "missing"), "missing", 0),
    Schedule("lost-commit", "rollback", BOTH, MATCH, "commit", 1),
    Schedule("lost-rollback", "rollback", BOTH, Outcome("handoff", "empty"), "rollback", 0),
    Schedule("read-timeout", "rollback", BOTH, Outcome("handoff", "timeout"), "commit", 1),
    Schedule("read-locked", "rollback", BOTH, Outcome("handoff", "locked"), "commit", 1),
    Schedule("replica", "rollback", BOTH, Outcome("handoff", "not_primary"), "commit", 1),
    Schedule("swapped", "rollback", BOTH, Outcome("handoff", "wrong_order"), "commit", 1),
)


@dataclass(frozen=True)
class Observation:
    scenario: str
    condition: str
    prior_reason: str
    retries: int
    calls: tuple[str, ...]
    reply: bool | str | None
    writes: int
    saved: bool
    result: Outcome | None
    errors: tuple[str, ...]


def example() -> Review:
    return Review(prior.example(), Decision("review", "locked"), 0)


def requests(model: Model) -> tuple[Intent, ...]:
    source = next(r for r in deferred_report.report().runs if r.model == model)
    return source_requests(source)


def source_requests(source: deferred_report.Run) -> tuple[Intent, ...]:
    items = prior.requests(source.model)
    if len(items) != source.orders or len(items) * len(BASE) != source.review:
        raise ValueError("실습 66의 잔여 검토 수가 다릅니다.")
    return items


def _state(db: Ledger) -> State | None:
    return db.state if isinstance(db, prior.Script) else db.observed_state()


def _attempt(db: Ledger, schedule: Schedule) -> bool:
    rollback = schedule.name == "lost-rollback"
    if not isinstance(db, prior.Script):
        return db.guarded_claim(rollback=rollback)
    if schedule.start == "pending":
        raise BlockingIOError("진행 중인 트랜잭션")
    matched = db.state == State(db.item.revision, None)
    if matched and not rollback:
        db.state = State(db.item.revision + 1, db.item.key)
    return matched


def observe(
    db: Ledger, review: Review, case: prior.Case, schedule: Schedule, resolver: Resolver | None
) -> Observation:
    """Base runs use the actual remaining ledger. Each control gets an isolated reset."""
    validate_review(review)
    item = review.intent
    if schedule.name != "base":
        db.start(item, replace(case, start=schedule.start))
    calls = []
    reply = None
    writes = 0

    def claim():
        nonlocal reply, writes
        calls.append("claim")
        if tuple(calls) != ("claim",) or review.retries or not schedule.calls:
            raise ValueError("접수 한도 또는 순서 위반")
        try:
            applied = _attempt(db, schedule)
        except BlockingIOError:
            reply = "locked"
            raise
        writes = int(applied and schedule.name != "lost-rollback")
        if schedule.name in ("lost-commit", "lost-rollback"):
            reply = "timeout"
            raise TimeoutError("접수 응답 유실")
        reply = applied
        return applied

    def read():
        calls.append("read")
        if tuple(calls) != BOTH or reply == "locked":
            raise ValueError("원장 조회 한도 또는 순서 위반")
        binding, state = (item.binding, db.state) if isinstance(db, prior.Script) else db.receipt()
        if binding != item.binding or state != _state(db):
            raise ValueError("응답과 별도 원장 관측이 다릅니다.")
        if schedule.name == "read-timeout":
            raise TimeoutError("조회 시간 초과")
        if schedule.name == "read-locked":
            raise BlockingIOError("조회 잠금")
        if schedule.name == "swapped":
            binding = digest(["other-order", binding])
        return Proof(binding, "replica" if schedule.name == "replica" else "primary", state)

    result = None
    try:
        if _state(db) != prior.snapshot(item, schedule.start):
            raise ValueError("재현 시작 상태가 다릅니다.")
        if resolver is None:
            # Exercise the prescribed I/O only. Do not produce a learner decision.
            for op in schedule.calls:
                fault = FAULTS.get((schedule.name, op))
                try:
                    if op == "claim":
                        claim()
                    else:
                        proof = read()
                        validate_proof(proof)
                        if (proof.source == "replica") != (schedule.name == "replica") or (
                            (proof.binding != item.binding) != (schedule.name == "swapped")
                        ):
                            raise ValueError("대조 응답이 예상과 다릅니다.")
                except (BlockingIOError, TimeoutError) as error:
                    if type(error) is not fault:
                        raise
                else:
                    if fault:
                        raise ValueError("예정한 장애를 재현하지 못했습니다.")
        else:
            result = resolver(review, claim, read)
            if not isinstance(result, Outcome):
                raise ValueError("Outcome으로 반환하세요.")
    finally:
        if schedule.start == "pending":
            db.finish()
    final = _state(db)
    checks = {
        "calls": tuple(calls) == schedule.calls,
        "state": final == prior.snapshot(item, schedule.final),
        "writes": writes == schedule.writes,
        "result": resolver is None or result == schedule.expected,
    }
    return Observation(
        case.name,
        schedule.name,
        review.prior.reason,
        review.retries,
        tuple(calls),
        reply,
        writes,
        final == State(item.revision + 1, item.key),
        result,
        tuple(k for k, v in checks.items() if not v),
    )


FAULTS = {
    ("held", "claim"): BlockingIOError,
    ("lost-commit", "claim"): TimeoutError,
    ("lost-rollback", "claim"): TimeoutError,
    ("read-timeout", "read"): TimeoutError,
    ("read-locked", "read"): BlockingIOError,
}


def run(
    batch: tuple[Intent, ...], db: Ledger, resolver: Resolver | None = None
) -> tuple[Observation, ...]:
    if not batch or len({i.binding for i in batch}) != len(batch):
        raise ValueError("중복 없는 신청이 필요합니다.")
    records = []
    for item in batch:
        selected = []
        for case in prior.CASES:
            row = prior.execute(item, case, db, recover)
            if row.errors:
                raise ValueError("기존 복구 경로가 다릅니다.")
            current = (
                replace(item, route=Route("검토", "unconfirmed"))
                if case.name == "unverified"
                else item
            )
            ticket = Ticket(current, row.result)
            expected = (
                deferred_trial.BASE if case.name in deferred_trial.TARGETS else deferred_trial.KEEP
            )
            later = deferred_trial.observe(db, ticket, case.name, expected, verify_later)
            if later.errors:
                raise ValueError("실습 66 재확인 결과가 다릅니다.")
            if row.result.action != "review" or later.result != Result("keep", "unchanged"):
                continue
            if case.name not in BASE:
                raise ValueError("예상하지 못한 잔여 검토입니다.")
            selected.append(case.name)
            review = Review(current, row.result, row.calls.count("retry"))
            scenarios = (LOCK, *CONTROLS) if case.name == "in-flight" else (BASE[case.name],)
            for schedule in scenarios:
                records.append(observe(db, review, case, schedule, resolver))
        if tuple(selected) != tuple(BASE):
            raise ValueError("잔여 검토 경로를 확인하세요.")
    return tuple(records)
