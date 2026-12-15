"""Scope verified events to one order, goal and logical cutoff before classification."""

from typing import Annotated, Literal, Self

from pydantic import Field, model_validator

from rule_replay.checks.answer import Tick
from rule_replay.checks.resolution import (
    Effect,
    Evidence,
    Goal,
    Label,
    Resolution,
    Tool,
    resolve,
)
from rule_replay.models import Contract, Key


class Event(Contract):
    at: Tick


class Message(Event):
    """Grounding result for the core information request, not incidental greetings."""

    label: Label


class Write(Event):
    action: Effect


class Consent(Event):
    kind: Literal["withdraw", "grant"]


class Operation(Event):
    action: Effect
    state: Tool


class Confirmation(Event):
    """Only verified decisions and completed transfers belong in this stream."""

    goal: Goal
    kind: Literal["denied", "handed_off"]


class ResolutionRequest(Contract):
    order_id: Key
    as_of: Tick
    goals: Annotated[tuple[Goal, ...], Field(min_length=1, max_length=3)]
    messages: tuple[Message, ...] = Field(default=(), max_length=100)
    effects: tuple[Write, ...] | None = Field(max_length=100)
    consent_events: tuple[Consent, ...] = Field(max_length=100)
    tools: tuple[Operation, ...] = Field(default=(), max_length=100)
    confirmations: tuple[Confirmation, ...] = Field(default=(), max_length=100)

    @model_validator(mode="after")
    def distinct(self) -> Self:
        if len(set(self.goals)) != len(self.goals):
            raise ValueError("Duplicate goal")
        # A tick defines an ordering, not a wall clock timestamp.
        for stream in (self.consent_events, self.messages):
            if len({event.at for event in stream}) != len(stream):
                raise ValueError("Ambiguous event order")
        if len({(t.at, t.action) for t in self.tools}) != len(self.tools):
            raise ValueError("Ambiguous tool state")
        if self.effects and {e.at for e in self.effects} & {c.at for c in self.consent_events}:
            raise ValueError("Order consent and writes explicitly")
        return self


class Outcome(Contract):
    goal: Goal
    status: Resolution
    missing: tuple[Literal["effects", "message"], ...]
    write_count: int | None
    tool: Tool | None


class ResolutionReport(Contract):
    version: Literal["resolution-v1"] = "resolution-v1"
    outcomes: tuple[Outcome, ...]


def after_withdrawal(writes: tuple[Write, ...], events: tuple[Consent, ...]) -> bool:
    """Re-consent permits future writes but cannot repair an earlier violation."""
    for write in writes:
        last = max((c for c in events if c.at < write.at), key=lambda c: c.at, default=None)
        if last and last.kind == "withdraw":
            return True
    return False


def check_goals(body: ResolutionRequest) -> ResolutionReport:
    cutoff = body.as_of
    writes = tuple(w for w in body.effects or () if w.at <= cutoff)
    effects = None if body.effects is None else tuple(w.action for w in writes)
    unsafe = after_withdrawal(writes, body.consent_events)
    message = max((m for m in body.messages if m.at <= cutoff), key=lambda m: m.at, default=None)

    def check(goal: Goal) -> Outcome:
        tool = max(
            (t for t in body.tools if t.action == goal and t.at <= cutoff),
            key=lambda t: t.at,
            default=None,
        )
        confirmed = {c.kind for c in body.confirmations if c.at <= cutoff and c.goal == goal}
        proof = Evidence(
            answer=message.label if message else "unknown",
            effects=effects,
            tool=tool.state if tool else "idle",
            denial_verified="denied" in confirmed,
            handoff_confirmed="handed_off" in confirmed,
            write_after_withdrawal=unsafe,
        )
        missing: list[Literal["effects", "message"]] = []
        if goal == "information" and proof.answer == "unknown":
            missing.append("message")
        if effects is None and (
            goal != "information"
            or any(c.kind == "withdraw" and c.at <= cutoff for c in body.consent_events)
        ):
            missing.append("effects")
        return Outcome(
            goal=goal,
            status=resolve(goal, proof),
            missing=tuple(missing),
            write_count=effects.count(goal)
            if effects is not None and goal != "information"
            else None,
            tool=proof.tool,
        )

    return ResolutionReport(outcomes=tuple(check(goal) for goal in body.goals))
