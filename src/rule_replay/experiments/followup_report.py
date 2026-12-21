"""Read-only canary simulation. Keep the archived verdict outside the planner."""

from typing import Literal

from pydantic import Field

from rule_replay.experiments import rollout
from rule_replay.experiments.followup import classify_window, plan_followup
from rule_replay.experiments.followup_inputs import (
    MAX_EXTRA,
    Checkpoint,
    Plan,
    Reading,
    Signal,
    Tail,
    checkpoints,
    simulate,
)
from rule_replay.models import Contract


class Selection(Contract):
    case: str = Field(pattern=r"^(normal|gap)-(0[1-9]|1[0-9]|20)$")
    tail: Tail = "none"
    budget: int = Field(default=1, ge=0, le=MAX_EXTRA)


class Hypothetical(Contract):
    tail: Tail
    budget: int
    consumed: tuple[Reading, ...]


class Report(Contract):
    source: str
    digest: rollout.Hash
    release_evidence: Literal[False] = False
    case: str
    recorded: Checkpoint
    hypothetical: Hypothetical
    signals: tuple[Signal, ...]
    plan: Plan


def report(selection: Selection) -> Report:
    point = checkpoints()[selection.case]
    study = simulate(point, selection.tail, selection.budget)
    plan = plan_followup(study)
    used = study.extra[: max(0, plan.slot - len(study.history))]
    capture = rollout.report().capture
    return Report(
        source=capture.protocol,
        digest=capture.digest,
        case=selection.case,
        recorded=point,
        hypothetical=Hypothetical(tail=selection.tail, budget=selection.budget, consumed=used),
        signals=tuple(classify_window(r) for r in study.history[: plan.slot] + used),
        plan=plan,
    )
