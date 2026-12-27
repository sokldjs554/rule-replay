"""Replay a predetermined interleaving on three DB connections, never on live orders."""

from dataclasses import dataclass, field

from rule_replay.experiments import handoff_backfill_report
from rule_replay.experiments import handoff_backfill_trial as prior
from rule_replay.experiments.handoff_closure import summarize_closures
from rule_replay.experiments.handoff_closure_inputs import Finding, Outcome, Summary
from rule_replay.experiments.handoff_closure_trial import TARGET, review
from rule_replay.experiments.handoff_finalize_inputs import Finalize, Guard, Receipt
from rule_replay.experiments.handoff_finalize_store import Store, projection
from rule_replay.experiments.handoff_inputs import ticket_for
from rule_replay.experiments.preflight_inputs import Model
from rule_replay.experiments.reconcile_pg import Postgres
from rule_replay.release.gate import Decision

# Independent labels for the exhausted retry. Every other incident remains pending.
EXPECTED = {
    "base": Finding("pending", "waiting"),
    "steady": Finding("resolved", "closed"),
    "reopened": Finding("unknown", "source_changed"),
    "revised": Finding("disputed", "ledger_changed"),
    "peer": Finding("resolved", "closed"),
    "lost_commit": Finding("resolved", "closed"),
    "lost_rollback": Finding("pending", "open"),
    "lost_reopen": Finding("unknown", "source_changed"),
}
LOST = ("lost_commit", "lost_rollback", "lost_reopen")


@dataclass(frozen=True)
class Trace:
    worker_writes: int
    peer_writes: int
    observed: Receipt = field(repr=False)
    direct: Receipt | None = field(repr=False)
    calls: tuple[str, ...]
    initial: Receipt = field(repr=False)
    finding: Finding | None


@dataclass(frozen=True)
class Group:
    condition: str
    traces: tuple[Trace, ...]
    summary: Summary | None
    decision: Decision | None


@dataclass(frozen=True)
class Run:
    model: Model
    orders: int
    cases: int
    groups: tuple[Group, ...]


class Attempt:
    """Fault injector and call recorder. No access to the learner's verdict."""

    def __init__(self, db: Store, case: prior.Case, condition: str):
        self.db, self.case, self.condition = db, case, condition
        self.calls = []
        self.worker = self.peer = 0
        self.direct = self.initial = self.readback = None
        self.history = case.sample.history
        event = self.history.event
        self.incident = event.incident
        proof = case.sample.proof
        if proof.state is None or proof.state.owner is None or self.history.through != 3:
            raise ValueError("실습 73의 저장된 대조 자료를 확인하세요.")
        self.guard = Guard(
            ticket_for(event), 3, proof.binding, proof.state.owner, proof.state.revision
        )
        db.seed(self.guard)

    def fetch(self, key, seqs):
        self.calls.append("fetch")
        if key != self.incident or seqs != (2,) or type(seqs[0]) is not int:
            raise ValueError("잘못된 보고 조회입니다.")
        return self.case.response

    def read(self):
        self.calls.append("read")
        row = self.db.lookup(self.incident)
        if row is None or row.proof != self.case.sample.proof:
            raise ValueError("종결 전 원장이 다릅니다.")
        self.initial = row
        return row.proof

    def close(self, guard):
        self.calls.append("close")
        if self.calls != ["fetch", "read", "close"] or guard != self.guard:
            raise ValueError("종결 요청 순서 또는 조건이 다릅니다.")
        if self.condition in ("reopened", "revised"):
            self.db.change(self.incident, reopen=self.condition == "reopened")
        if self.condition == "peer":
            _, self.peer = self.db.close(guard, peer=True)
        result, self.worker = self.db.close(guard, rollback=self.condition == "lost_rollback")
        if self.condition in LOST:
            if self.condition == "lost_reopen":
                self.db.change(self.incident, reopen=True)
            raise TimeoutError("종결 응답 유실")
        self.direct = result
        return result

    def lookup(self, incident):
        self.calls.append("lookup")
        if incident != self.incident or self.condition not in LOST:
            raise ValueError("허용되지 않은 종결 재조회입니다.")
        self.readback = self.db.lookup(incident)
        return self.readback

    def observe(self, finding: Finding | None) -> Trace:
        row = self.db.lookup(self.incident)
        expected = ("fetch", "read", "close") + (("lookup",) if self.condition in LOST else ())
        writes = int(self.condition in ("steady", "lost_commit", "lost_reopen"))
        peer = int(self.condition == "peer")
        if (
            tuple(self.calls) != expected
            or self.initial is None
            or row is None
            or (self.worker, self.peer) != (writes, peer)
            or row.closed_at != (3 if writes + peer else None)
            or (self.readback if self.condition in LOST else self.direct) != row
        ):
            raise ValueError(f"{self.condition} 호출 순서와 저장된 종결 표시를 확인하세요.")
        return Trace(
            self.worker, self.peer, row, self.direct, tuple(self.calls), self.initial, finding
        )


def _fixture(attempt: Attempt) -> None:
    """Exercise the known fixture operations only. Never infer or return a finding."""
    attempt.fetch(attempt.incident, (2,))
    attempt.read()
    try:
        attempt.close(attempt.guard)
    except TimeoutError:
        attempt.lookup(attempt.incident)


def _forbidden(*args):
    raise ValueError("보고가 없는 사건에는 조회나 종결 요청을 할 수 없습니다.")


def _group(
    batch: prior.Batch, condition: str, pg: Postgres | None, finalize: Finalize | None
) -> Group:
    traces = []
    outcomes = []
    source = "base" if condition == "base" else "stable"
    with projection(pg) as db:
        for case in batch.groups[source]:
            sample = case.sample
            history = sample.history
            active = condition != "base" and sample.scenario == TARGET
            claimed = False
            if active:
                attempt = Attempt(db, case, condition)
                if finalize is None:
                    _fixture(attempt)
                else:
                    result = finalize(
                        history, 1, attempt.fetch, attempt.read, attempt.close, attempt.lookup
                    )
                trace = attempt.observe(result if finalize is not None else None)
                traces.append(trace)
                claimed = trace.observed.closed_at is not None
            elif finalize is not None:
                result = finalize(history, 1, _forbidden, _forbidden, _forbidden, _forbidden)
            if finalize is not None:
                expected = EXPECTED[condition if active else "base"]
                if result != expected:
                    raise ValueError(f"{condition} / {sample.scenario} 기대 판정 {expected}")
                outcomes.append(Outcome(history.event.incident, claimed, result.status))
    if len(traces) != (batch.source.orders if condition != "base" else 0):
        raise ValueError("대조 사건 수가 다릅니다.")
    if finalize is None:
        return Group(condition, tuple(traces), None, None)
    summary = summarize_closures(batch.source.roster, tuple(outcomes))
    decision = review(batch.source, summary)
    if decision.status != ("block" if condition == "lost_reopen" else "hold"):
        raise ValueError("종결 표시와 합성 심사 결과가 일치하지 않습니다.")
    return Group(condition, tuple(traces), summary, decision)


def replay(pg: Postgres | None = None, finalize: Finalize | None = None) -> tuple[Run, ...]:
    return from_backfill(prior.replay(pg), pg, finalize)


def from_backfill(
    batches: tuple[prior.Batch, prior.Batch], pg: Postgres | None, finalize: Finalize | None
) -> tuple[Run, ...]:
    handoff_backfill_report.project(batches)
    return tuple(
        Run(
            b.source.model,
            b.source.orders,
            len(b.source.roster),
            tuple(_group(b, name, pg, finalize) for name in EXPECTED),
        )
        for b in batches
    )
