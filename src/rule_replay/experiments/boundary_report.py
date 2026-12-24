"""Reconstruct public boundary evidence from the locked capture. Never run a model here."""

from typing import Literal

from rule_replay.experiments import boundary_trial
from rule_replay.experiments.boundary import audit_boundary
from rule_replay.experiments.boundary_inputs import Attempt, Audit, Pair
from rule_replay.models import Contract, Outcome
from rule_replay.policy.document import digest

FINGERPRINT = "a24cefb0ba8108a4c3d58fa5ba9d57b20f25f6915ca5a9dd3877f920dbfc2030"


class Step(Contract):
    original: Outcome | None
    called: bool
    reply: Outcome | None
    shadow: Outcome | None
    candidate: Outcome | None


class Decisions(Contract):
    inside: Step
    outside: Step
    conflict: Outcome | None


class Comparison(Contract):
    seconds: int
    observed: Decisions
    injected: Decisions


class Report(Contract):
    dataset: Literal["boundary-61"] = "boundary-61"
    audit: Audit
    comparisons: tuple[Comparison, ...]
    release_evidence: Literal[False] = False


def _step(attempt: Attempt) -> Step:
    t = attempt.trace
    return Step(
        original=t.original,
        called=t.called,
        reply=t.reply,
        shadow=t.shadow,
        candidate=attempt.candidate,
    )


def _decisions(pair: Pair) -> Decisions:
    return Decisions(
        inside=_step(pair.inside), outside=_step(pair.outside), conflict=pair.conflict
    )


def replay() -> Report:
    rows = boundary_trial.replay()
    audit = audit_boundary(rows)
    indexed = {(pair.margin, pair.arm): pair for pair in rows}
    return Report(
        audit=audit,
        comparisons=tuple(
            Comparison(
                seconds=s,
                observed=_decisions(indexed[s, "observed"]),
                injected=_decisions(indexed[s, "injected"]),
            )
            for s in sorted({row.margin for row in rows})
        ),
    )


def report() -> Report:
    result = replay()
    if digest(result.model_dump(mode="json")) != FINGERPRINT:
        raise ValueError("경계 검증 결과가 고정 기록과 다릅니다.")
    return result


if __name__ == "__main__":
    print(report().model_dump_json(indent=2))
