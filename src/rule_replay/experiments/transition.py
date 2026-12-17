"""Isolated policy transition experiment. No oracle, replay persistence or release gate."""

from datetime import date, datetime, time
from typing import Literal, Self

from pydantic import field_validator, model_validator

from rule_replay.compare import sandbox
from rule_replay.models import (
    KST,
    Clause,
    Contract,
    Document,
    Outcome,
    Scenario,
    Transition,
)
from rule_replay.policy.document import digest
from rule_replay.policy.transition import Resolution, TransitionInput, resolve_transition


class Order(Contract):
    purchased_on: date
    requested_on: date
    transition: Transition = "unspecified"

    @field_validator("purchased_on", "requested_on", mode="before")
    @classmethod
    def calendar_date(cls, value):
        if (
            isinstance(value, str)
            and len(value) == 10
            and date.fromisoformat(value).isoformat() == value
        ):
            return value
        if type(value) is date:
            return value
        raise ValueError("Use a calendar date")

    @model_validator(mode="after")
    def chronological(self) -> Self:
        if self.purchased_on > self.requested_on:
            raise ValueError("Invalid order dates")
        return self

    def scenario(self) -> Scenario:
        purchase = datetime.combine(self.purchased_on, time.min, KST)
        return Scenario(
            id="transition-preview",
            family="transition",
            title="일반 상품 반품",
            intent="return",
            product="general",
            question="반품할 수 있나요?",
            references=["standard"],
            purchase=purchase,
            receipt=purchase,
            requested=datetime.combine(self.requested_on, time.min, KST),
        )


class Observation(Contract):
    outcome: Outcome
    response: str
    tickets: int | None
    receipts: int | None

    @classmethod
    def from_trace(cls, trace: sandbox.TraceV3) -> Self:
        effects = trace.observed.effects
        return cls(
            outcome=trace.observed.fields["decision"],
            response=trace.response,
            tickets=effects.count("ticket") if effects is not None else None,
            receipts=len(trace.receipts) if trace.receipts is not None else None,
        )


class Report(Contract):
    mode: Literal["transition-preview-v1"] = "transition-preview-v1"
    inputs: TransitionInput
    resolution: Resolution
    baseline: Observation
    experiment: Observation


def standard(doc: Document) -> Clause:
    clause = next((c for c in doc.clauses if c.subject == "general" and c.key == "standard"), None)
    if doc.problems or not clause or (clause.anchor, clause.unit) != ("purchase", "calendar_day"):
        raise sandbox.UnsupportedSimulation
    return clause


def evaluate_windows(
    case: Scenario,
    before: Document,
    after: Document,
    *,
    transition: Transition | None = None,
) -> TransitionInput:
    """Evaluate both clauses without running tools or assuming which version applies."""
    purchased = case.purchase.astimezone(KST).date()
    if (
        case.intent != "return"
        or case.product != "general"
        or purchased < before.policy.effective_from
        or before.policy.effective_from >= after.policy.effective_from
    ):
        raise sandbox.UnsupportedSimulation
    return TransitionInput(
        purchased_on=purchased,
        requested_on=case.requested.astimezone(KST).date(),
        effective_on=after.policy.effective_from,
        transition=transition if transition is not None else after.policy.transition,
        old=sandbox.window_decision(case, standard(before)),
        new=sandbox.window_decision(case, standard(after)),
    )


def run(
    case: Scenario,
    before: Document,
    after: Document,
    *,
    transition: Transition | None = None,
) -> tuple[TransitionInput, Resolution, sandbox.TraceV3]:
    """Compute both windows, then execute the resolved decision exactly once."""
    inputs = evaluate_windows(case, before, after, transition=transition)
    result = resolve_transition(inputs)
    run_id = digest(
        [
            "transition-preview-v1",
            case.model_dump(mode="json"),
            before.digest,
            after.digest,
            inputs.transition,
            result.outcome,
            result.reason,
        ]
    )
    doc = before if result.candidates == ("old",) else after
    trace = sandbox.execute_decision(
        case,
        doc,
        standard(doc),
        result.outcome,
        "none",
        None,
        run_id,
        joint_denial=result.outcome == "거절" and len(result.candidates) == 2,
    )
    return inputs, result, trace


def preview(body: Order, before: Document, after: Document) -> Report:
    case = body.scenario()
    inputs, resolution, trace = run(case, before, after, transition=body.transition)
    return Report(
        inputs=inputs,
        resolution=resolution,
        baseline=Observation.from_trace(sandbox.simulate(case, after, "none")),
        experiment=Observation.from_trace(trace),
    )
