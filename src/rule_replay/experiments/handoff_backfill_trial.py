"""Freeze bounded source reads on the same handoff roster as lab 72."""

from dataclasses import dataclass, field, replace

from rule_replay.experiments import handoff_closure_report
from rule_replay.experiments import handoff_closure_trial as prior
from rule_replay.experiments.handoff_backfill_inputs import Patch, Restore
from rule_replay.experiments.handoff_backfill_store import archive
from rule_replay.experiments.handoff_closure import summarize_closures
from rule_replay.experiments.handoff_closure_inputs import Finding, Outcome, Update
from rule_replay.experiments.handoff_inputs import Notice, ticket_for
from rule_replay.experiments.reconcile_pg import Postgres

CONDITIONS = ("base", "stable", "moved", "missing", "hold", "empty")
# Fixed targets for the exhausted retry only. Other handoffs have no reports.
EXPECTED = {
    "base": (Finding("pending", "waiting"), 0, 0),
    "stable": (Finding("resolved", "matched"), 1, 1),
    "moved": (Finding("unknown", "source_changed"), 1, 0),
    "missing": (Finding("unknown", "gap"), 1, 0),
    "hold": (Finding("pending", "hold"), 1, 0),
    "empty": (Finding("disputed", "empty"), 1, 1),
}


@dataclass(frozen=True)
class Case:
    sample: prior.Sample = field(repr=False)
    response: Patch | None


@dataclass(frozen=True)
class Batch:
    source: prior.Batch = field(repr=False)
    groups: dict[str, tuple[Case, ...]]


def _capture(db, condition, base, gap):
    if condition == "base" or gap.scenario != prior.TARGET:
        return Case(base, None)

    event = gap.history.event
    ticket = ticket_for(event)
    done, first = gap.history.updates
    middle = Update(2, Notice(ticket, "hold"))
    sample = replace(gap, claimed=condition in ("stable", "moved", "empty"))
    if condition == "hold":
        original = Update(1, Notice(ticket, "recorded"))
        sample = replace(gap, history=replace(gap.history, through=2, updates=(original,)))
        db.append(original)
        db.append(middle)
    else:
        if condition == "empty":
            sample = replace(sample, proof=base.proof, late_writes=0)
        db.append(first)
        if condition != "missing":
            db.append(middle)
        db.append(done)
        if condition == "moved":
            db.append(Update(4, Notice(ticket, "hold")))

    # Capture the fixed query now. The replay callback checks the exact request independently.
    return Case(sample, db.fetch(event.incident, (2,)))


def replay(pg: Postgres | None = None) -> tuple[Batch, Batch]:
    return from_closures(prior.replay(pg), pg)


def from_closures(
    sources: tuple[prior.Batch, prior.Batch], pg: Postgres | None = None
) -> tuple[Batch, Batch]:
    handoff_closure_report.project(sources)
    batches = []
    for source in sources:
        groups = {}
        for condition in CONDITIONS:
            with archive(pg) as db:
                groups[condition] = tuple(
                    _capture(db, condition, base, gap)
                    for base, gap in zip(source.groups["base"], source.groups["gap"], strict=True)
                )
        batches.append(Batch(source, groups))
    small, large = batches
    return small, large


@dataclass(frozen=True)
class Observation:
    outcome: Outcome
    finding: Finding
    requested: tuple[int, ...]
    reads: int


def inspect(case: Case, condition: str, restore: Restore) -> Observation:
    sample = case.sample
    history = sample.history
    incident = history.event.incident
    expected, fetches, reads = EXPECTED[condition if sample.scenario == prior.TARGET else "base"]
    calls = []

    def fetch(key, seqs):
        calls.append(("fetch", key, seqs))
        if (
            case.response is None
            or key != incident
            or seqs != (2,)
            or type(seqs[0]) is not int
            or len(calls) != 1
        ):
            raise ValueError("원본에서 필요한 순번만 한 번 조회하세요.")
        return case.response

    def read():
        calls.append(("read",))
        return sample.proof

    finding = restore(history, 1, fetch, read)
    if (
        not isinstance(finding, Finding)
        or finding != expected
        or calls != [("fetch", incident, (2,))] * fetches + [("read",)] * reads
    ):
        raise ValueError(
            f"{condition} / {sample.scenario} 기대 판정 {expected}, 원본 {fetches}회, 원장 {reads}회"
        )
    return Observation(
        Outcome(incident, sample.claimed, finding.status),
        finding,
        next((c[2] for c in calls if c[0] == "fetch"), ()),
        calls.count(("read",)),
    )


def measure(batch: Batch, condition: str, restore: Restore):
    checked = tuple(inspect(case, condition, restore) for case in batch.groups[condition])
    rows = tuple(o.outcome for o in checked)
    result = summarize_closures(batch.source.roster, rows)
    decision = prior.review(batch.source, result)
    expected = "block" if condition in ("moved", "empty") else "hold"
    if decision.status != expected:
        raise ValueError("잘못된 완료 표시 또는 배포 보류 조건을 확인하세요.")
    return result, decision, checked


def check(batch: Batch, condition: str, restore: Restore):
    result, decision, checked = measure(batch, condition, restore)
    return result, decision, sum(bool(o.requested) for o in checked), sum(o.reads for o in checked)
