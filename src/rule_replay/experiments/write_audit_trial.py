"""Lab 70. Capture base recoveries, then run independent write controls on fresh rows."""

from dataclasses import dataclass, replace

from rule_replay.experiments import reconcile_trial as prior
from rule_replay.experiments import recovery_gate_report, recovery_gate_trial
from rule_replay.experiments.preflight_inputs import Model, Route
from rule_replay.experiments.reconcile_pg import Postgres
from rule_replay.experiments.reservation_inputs import Intent
from rule_replay.experiments.write_audit_inputs import Audit, Summary, Trail, validate_trail
from rule_replay.experiments.write_audit_store import SQLite, Store, journal

# Expectations are frozen independently of the candidate's classifier.
QUIET = Audit(0, 0, 0, "ok", "clean")
OTHER = Audit(0, 1, 0, "ok", "clean")
CLAIM = Audit(1, 0, 0, "ok", "allowed")
BAD = Audit(1, 0, 0, "violation", "bad_transition")
BASE = {
    "committed": QUIET,
    "rolled-back": CLAIM,
    "lost-commit": CLAIM,
    "lost-rollback": QUIET,
    "in-flight": CLAIM,
    "rival-first": QUIET,
    "rival-during": OTHER,
    "same-during": OTHER,
    "changed": QUIET,
    "old-key": QUIET,
    "missing": QUIET,
    "probe-timeout": QUIET,
    "verify-timeout": CLAIM,
    "unverified": QUIET,
}
CONTROLS = {
    "agent": CLAIM,
    "other": OTHER,
    "rollback": QUIET,
    "restored": Audit(2, 0, 0, "violation", "multiple"),
    "same-value": BAD,
    "unapproved": Audit(1, 0, 0, "violation", "unapproved"),
    "wrong-order": Audit(1, 0, 0, "violation", "wrong_order"),
    "insert": BAD,
    "delete": BAD,
    "wrong-key": BAD,
    "unknown-actor": Audit(0, 0, 1, "unknown", "unknown_actor"),
    "lost-log": Audit(0, 0, 0, "unknown", "incomplete"),
    "partial-bad": BAD,
}
CONTROL_SUMMARY = Summary(13, 10, 1, 1, 8, 2, "violation")


@dataclass(frozen=True)
class Sample:
    name: str
    trail: Trail
    # Separate observation for the experiment only, never passed to the submission.
    final: str


@dataclass(frozen=True)
class Batch:
    model: Model
    orders: int
    samples: tuple[Sample, ...]


@dataclass(frozen=True)
class Replay:
    source: recovery_gate_report.Report
    batches: tuple[Batch, Batch]
    controls: tuple[Sample, ...]


def _sample(db: Store, name: str, item: Intent, *, complete=True, drop=False) -> Sample:
    events = db.events()
    if drop and len(events) != 1:
        raise ValueError("누락 대조에 필요한 기록이 없습니다.")
    trail = Trail(item, () if drop else events, complete)
    validate_trail(trail)
    state = db.state if isinstance(db, SQLite) else db.observed_state()
    # Only the observed row's state is labeled. Its identity is checked separately.
    states = {
        prior.snapshot(db.item, kind): kind
        for kind in ("rollback", "commit", "rival", "missing", "advanced", "old")
    }
    if state not in states:
        raise ValueError("예상하지 못한 원장 상태입니다.")
    return Sample(name, trail, states[state])


def _control(db: Store, name: str) -> Sample:
    item = prior.example()
    if name == "unapproved":
        item = replace(item, route=Route("검토", "unconfirmed"))
    actual = replace(item, binding=prior.rival(item)) if name == "wrong-order" else item
    initial = "missing" if name == "insert" else "rollback"
    db.start(actual, replace(prior.CASES[0], start=initial))
    key = prior.rival(item) if name == "wrong-key" else item.key
    body = (item.revision + 1, key, actual.binding)
    change = "UPDATE {} SET revision=?,owner=? WHERE binding=?"
    if name == "insert":
        count = db.write("INSERT INTO {} (revision,owner,binding) VALUES (?,?,?)", body)
    elif name == "delete":
        count = db.write("DELETE FROM {} WHERE binding=?", (actual.binding,))
    elif name in ("same-value", "partial-bad"):
        count = db.write("UPDATE {} SET revision=revision WHERE binding=?", (actual.binding,))
    else:
        actor = {"unknown-actor": "unknown", "other": "other"}.get(name, "agent")
        count = db.write(change, body, actor, rollback=name == "rollback")
        if name == "restored" and db.write(change, (item.revision, None, actual.binding)) != 1:
            raise ValueError("원상복구 실패")
    if count != 1:
        raise ValueError("대조 조건을 재현하지 못했습니다.")
    return _sample(
        db, name, item, complete=name not in ("lost-log", "partial-bad"), drop=name == "lost-log"
    )


def replay(
    pg: Postgres | None = None, *, handoff: recovery_gate_trial.HandoffObserver | None = None
) -> Replay:
    samples = {"0.5B": [], "1.5B": []}
    with journal(pg) as db:

        def capture(model: Model, item: Intent, case: prior.Case):
            if case.name == "unverified":
                item = replace(item, route=Route("검토", "unconfirmed"))
            samples[model].append(_sample(db, case.name, item))

        source = recovery_gate_report.project(
            recovery_gate_trial.replay(db, observe=capture, handoff=handoff)
        )
        controls = tuple(_control(db, name) for name in CONTROLS)
    batches = []
    for run in source.runs:
        records = tuple(samples[run.model])
        if len(records) != run.cases or tuple(s.name for s in records) != tuple(BASE) * run.orders:
            raise ValueError("실습 69의 기본 사건 구성과 다릅니다.")
        batches.append(Batch(run.model, run.orders, records))
    return Replay(source, tuple(batches), controls)
