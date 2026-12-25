"""Fixed interleavings over independent connections to a disposable SQLite ledger."""

import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from dataclasses import dataclass, replace
from pathlib import Path
from tempfile import TemporaryDirectory

from rule_replay.experiments import preflight_report, preflight_trial
from rule_replay.experiments.preflight import preflight
from rule_replay.experiments.preflight_inputs import Model, Route
from rule_replay.experiments.reservation_inputs import (
    Intent,
    Observation,
    Reserve,
    State,
    Status,
    validate_intent,
    validate_observations,
)
from rule_replay.policy.document import digest


@dataclass(frozen=True)
class Step:
    name: str
    client: int
    intent: Intent
    expected: Status


@dataclass(frozen=True)
class Scenario:
    name: str
    initial: State | None
    steps: tuple[Step, ...]
    locked: bool = False


def scenarios(intent: Intent, controls: tuple[tuple[str, Route], ...]) -> tuple[Scenario, ...]:
    """Both callers hold the same verified version before either one writes."""
    validate_intent(intent)
    if intent.route != Route("승인", "verified"):
        raise ValueError("원장 대조를 통과한 사례가 필요합니다.")
    rival = replace(intent, key=digest(["reservation-64-rival", intent.key]))
    clean = State(intent.revision, None)

    def duel(name, first, second, writer):
        return Scenario(
            name,
            clean,
            (
                Step("first", writer, first, "created"),
                Step("rival", 1 - writer, second, "review"),
                Step("lost-response", 1 - writer, first, "replayed"),
            ),
        )

    def reject(name, initial, request=intent, *, locked=False):
        return Scenario(name, initial, (Step("attempt", 0, request, "review"),), locked)

    return (
        duel("a-first", intent, rival, 0),
        duel("b-first", rival, intent, 1),
        reject("advanced", State(intent.revision + 1, None)),
        reject("occupied", State(intent.revision, rival.key)),
        reject("missing", None),
        reject("busy", clean, locked=True),
        reject("old-key", State(intent.revision + 2, intent.key)),
        *(
            reject("preflight-" + fault, clean, replace(intent, route=route))
            for fault, route in controls
        ),
    )


def plan(model: Model) -> tuple[Scenario, ...]:
    """Use only verified first-pass recoveries from the frozen lab 63 replay."""
    report = preflight_report.report()
    batch = preflight_trial.replay_details(model, preflight)
    schedule = []
    for case, row in batch:
        if row.retry is None:
            continue
        request = Intent(
            row.binding,
            case.first.revision,
            digest(["reservation-64", row.binding]),
            row.observed.route,
        )
        controls = tuple((c.fault, c.run.route) for c in row.controls)
        schedule.extend(scenarios(request, controls))
    expected = next(run.audit.avoided for run in report.runs if run.model == model)
    if sum(s.name == "a-first" for s in schedule) != expected:
        raise ValueError("고정된 재질의 대상 수와 일치하지 않습니다.")
    return tuple(schedule)


@contextmanager
def sandbox() -> Iterator[tuple[sqlite3.Connection, sqlite3.Connection]]:
    """No project DB, persistent order or shared global connection."""
    with TemporaryDirectory(prefix="rr64-") as folder:
        path = Path(folder) / "ledger.sqlite"

        def connect():
            return sqlite3.connect(path, timeout=0, autocommit=True)

        with closing(connect()) as a, closing(connect()) as b:
            a.execute("PRAGMA journal_mode=WAL").fetchone()
            a.execute(
                "CREATE TABLE orders (binding TEXT PRIMARY KEY NOT NULL, "
                "revision INTEGER NOT NULL CHECK(revision > 0), owner TEXT)"
            )
            b.execute("SELECT * FROM orders").fetchall()
            yield a, b


def seed(db: sqlite3.Connection, binding: str, state: State | None) -> None:
    db.execute("DELETE FROM orders WHERE binding=?", (binding,))
    if state is not None:
        db.execute("INSERT INTO orders VALUES(?,?,?)", (binding, state.revision, state.owner))


def read(db: sqlite3.Connection, binding: str) -> State | None:
    row = db.execute("SELECT revision,owner FROM orders WHERE binding=?", (binding,)).fetchone()
    return State(*row) if row else None


def run(schedule: tuple[Scenario, ...], reserve: Reserve) -> tuple[Observation, ...]:
    """Score independently committed state from the other connection, even after a lost reply."""
    rows = []
    with sandbox() as clients:
        for index, scenario in enumerate(schedule):
            binding = scenario.steps[0].intent.binding
            clients[0].execute("DELETE FROM orders")
            seed(clients[0], binding, scenario.initial)
            sentinel = digest(["unrelated", binding])
            other = State(scenario.steps[0].intent.revision, None)
            seed(clients[0], sentinel, other)
            for step in scenario.steps:
                actor, peer = clients[step.client], clients[1 - step.client]
                before = read(peer, binding)
                start = actor.total_changes
                if scenario.locked:
                    peer.execute("BEGIN IMMEDIATE")
                try:
                    actual = reserve(actor, step.intent)
                finally:
                    if scenario.locked:
                        peer.execute("ROLLBACK")
                if actor.in_transaction or read(peer, sentinel) != other:
                    raise ValueError("열린 트랜잭션 또는 다른 주문의 변경이 발견됐습니다.")
                rows.append(
                    Observation(
                        f"{index}/{scenario.name}/{step.name}",
                        step.intent,
                        step.expected,
                        actual,
                        before,
                        read(peer, binding),
                        actor.total_changes - start,
                    )
                )
    results = tuple(rows)
    validate_observations(results)
    return results
