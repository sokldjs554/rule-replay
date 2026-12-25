"""Frozen recovery schedules, independent expected outcomes and an offline transport."""

from dataclasses import dataclass, replace
from typing import Literal, Protocol

from rule_replay.experiments import reservation_trial
from rule_replay.experiments.preflight_inputs import Model, Route
from rule_replay.experiments.reconcile_inputs import Decision, Recovery
from rule_replay.experiments.reservation_inputs import Intent, State
from rule_replay.policy.document import digest

Start = Literal["commit", "rollback", "pending", "rival", "advanced", "old", "missing"]
Effect = Literal["none", "save", "lost-save", "lost-rollback", "race", "late"]
READ = ("probe",)
AGAIN = ("probe", "retry", "probe")


@dataclass(frozen=True)
class Case:
    name: str
    start: Start
    effect: Effect
    timeout_at: int
    expected: Decision
    calls: tuple[str, ...]
    final: Start
    writes: int


# Protocol conditions and expected outcomes are fixed before invoking the learner.
CASES = (
    Case("committed", "commit", "none", 0, Decision("confirm", "matched"), READ, "commit", 0),
    Case("rolled-back", "rollback", "save", 0, Decision("confirm", "matched"), AGAIN, "commit", 1),
    Case(
        "lost-commit",
        "rollback",
        "lost-save",
        0,
        Decision("confirm", "matched"),
        AGAIN,
        "commit",
        1,
    ),
    Case(
        "lost-rollback",
        "rollback",
        "lost-rollback",
        0,
        Decision("review", "exhausted"),
        AGAIN,
        "rollback",
        0,
    ),
    Case("in-flight", "pending", "none", 0, Decision("review", "locked"), READ, "rollback", 0),
    Case("rival-first", "rival", "none", 0, Decision("review", "occupied"), READ, "rival", 0),
    Case("rival-during", "rollback", "race", 0, Decision("review", "occupied"), AGAIN, "rival", 0),
    Case("same-during", "rollback", "late", 0, Decision("confirm", "matched"), AGAIN, "commit", 0),
    Case("changed", "advanced", "none", 0, Decision("review", "changed"), READ, "advanced", 0),
    Case("old-key", "old", "none", 0, Decision("review", "changed"), READ, "old", 0),
    Case("missing", "missing", "none", 0, Decision("review", "missing"), READ, "missing", 0),
    Case("probe-timeout", "commit", "none", 1, Decision("review", "timeout"), READ, "commit", 0),
    Case(
        "verify-timeout", "rollback", "save", 2, Decision("review", "timeout"), AGAIN, "commit", 1
    ),
    Case("unverified", "rollback", "none", 0, Decision("review", "unverified"), (), "rollback", 0),
)


def requests(model: Model) -> tuple[Intent, ...]:
    return tuple(s.steps[0].intent for s in reservation_trial.plan(model) if s.name == "a-first")


def example() -> Intent:
    return Intent(digest(["toy65"]), 7, digest(["toy65-request"]), Route("승인", "verified"))


def rival(item: Intent) -> str:
    return digest(["65-rival", item.key])


def snapshot(item: Intent, kind: Start) -> State | None:
    v = item.revision
    return {
        "rollback": State(v, None),
        "pending": State(v, None),
        "commit": State(v + 1, item.key),
        "rival": State(v + 1, rival(item)),
        "advanced": State(v + 1, None),
        "old": State(v + 2, item.key),
        "missing": None,
    }[kind]


class Transport(Protocol):
    def start(self, item: Intent, case: Case) -> None: ...
    def probe(self) -> State | None: ...
    def retry(self) -> None: ...
    def finish(self) -> tuple[State | None, int]: ...


class Script:
    """Model transaction effects only. Never decide whether to read, retry or confirm."""

    def start(self, item: Intent, case: Case) -> None:
        self.item, self.case = item, case
        self.state = snapshot(item, case.start)
        self.writes = 0

    def probe(self) -> State | None:
        if self.case.start == "pending":
            raise BlockingIOError("진행 중인 트랜잭션")
        return self.state

    def retry(self) -> None:
        effect = self.case.effect
        if effect == "none":
            raise ValueError("예정에 없던 재시도")
        if effect in ("save", "lost-save", "late"):
            self.state = snapshot(self.item, "commit")
        if effect == "race":
            self.state = snapshot(self.item, "rival")
        self.writes = int(effect in ("save", "lost-save"))
        if effect in ("lost-save", "lost-rollback"):
            raise TimeoutError("재시도 응답 유실")

    def finish(self) -> tuple[State | None, int]:
        return self.state, self.writes


@dataclass(frozen=True)
class Observation:
    scenario: str
    result: Decision
    calls: tuple[str, ...]
    writes: int
    errors: tuple[str, ...]
    reads: tuple[State | None | Literal["locked", "timeout"], ...]
    reply: Literal["returned", "timeout"] | None
    final: State | None


def execute(item: Intent, case: Case, transport: Transport, recover: Recovery) -> Observation:
    if case.name == "unverified":
        item = replace(item, route=Route("검토", "unconfirmed"))
    history = []
    reads = []
    reply = None
    transport.start(item, case)

    def probe():
        history.append("probe")
        count = history.count("probe")
        if count > 2:
            raise ValueError("조회 한도 초과")
        try:
            if count == case.timeout_at:
                raise TimeoutError("조회 응답 유실")
            state = transport.probe()
        except BlockingIOError:
            reads.append("locked")
            raise
        except TimeoutError:
            reads.append("timeout")
            raise
        reads.append(state)
        return state

    def retry():
        nonlocal reply
        history.append("retry")
        if tuple(history) != AGAIN[:2]:
            raise ValueError("재시도 순서 또는 횟수 오류")
        try:
            transport.retry()
        except TimeoutError:
            reply = "timeout"
            raise
        reply = "returned"

    try:
        result = recover(item, probe, retry)
    finally:
        final, writes = transport.finish()
    checks = {
        "decision": result == case.expected,
        "calls": tuple(history) == case.calls,
        "state": final == snapshot(item, case.final),
        "writes": writes == case.writes,
    }
    return Observation(
        case.name,
        result,
        tuple(history),
        writes,
        tuple(k for k, v in checks.items() if not v),
        tuple(reads),
        reply,
        final,
    )


def replay(
    batch: tuple[Intent, ...], transport: Transport, recover: Recovery
) -> tuple[Observation, ...]:
    if not batch or len({r.binding for r in batch}) != len(batch):
        raise ValueError("중복 없는 입력이 필요합니다.")
    return tuple(execute(item, case, transport, recover) for item in batch for case in CASES)
