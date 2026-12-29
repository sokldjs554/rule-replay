"""Read-only evidence from the recorded sandbox rollout experiment."""

import gzip
import json
import zlib
from functools import lru_cache
from importlib.resources import files
from typing import Annotated, Literal, Self

from pydantic import Field, StrictBool, StrictInt, model_validator

from rule_replay.experiments.rollout_stats import (
    ROUNDS,
    SCENARIOS,
    Number,
    Observation,
    RolloutStats,
    Route,
    Scenario,
    Verdict,
    assess,
    summarize,
)
from rule_replay.models import Contract, Key
from rule_replay.policy.document import digest
from rule_replay.release import gate, monitor

Hash = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
Commit = Annotated[str, Field(pattern=r"^[0-9a-f]{40}$")]


class Step(Route):
    step: Literal["verify", "approve", "canary", "sampled", "observe", "advance"]
    status: Literal[200, 201, 409]
    revision: Annotated[StrictInt, Field(ge=1)]
    generation: Literal[1, 2]
    decision: gate.Status
    reasons: tuple[gate.Reason, ...]
    stale: StrictBool
    ready: StrictBool


class Event(Contract):
    action: Literal["verify", "approve", "canary", "observe", "advance", "rollback"]
    percent: Literal[5, 25, 100] | None
    reason: Literal["incident"] | None
    window: monitor.Window | None
    elapsed_s: Annotated[StrictInt, Field(ge=0)]


class Trial(Contract):
    scenario: Scenario
    number: Number
    release_id: Annotated[str, Field(pattern=r"^[0-9a-f]{32}$")]
    fault: Literal["none", "missing", "reject", "refund", "duplicate", "stale_limit"]
    conversations: tuple[Key, Key]
    commit: Commit
    original_bundle: Hash
    final_bundle: Hash
    steps: tuple[Step, ...] = Field(min_length=3)
    events: tuple[Event, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def trace(self) -> Self:
        if tuple(monitor.recorded_bucket(c) for c in self.conversations) != (0, 99):
            raise ValueError("Unexpected probe buckets")
        if (self.scenario == "failure") != (self.fault != "none"):
            raise ValueError("Mismatched injected fault")
        if tuple(s.step for s in self.steps[:3]) != ("verify", "approve", "canary"):
            raise ValueError("Missing initial requests")
        if self.steps[0].status != 201 or self.steps[-1].revision != len(self.events):
            raise ValueError("Incomplete release history")
        prior = 0
        for i, step in enumerate(self.steps):
            if (i > 0 and step.status == 201) or (
                i >= 3 and step.step in ("verify", "approve", "canary")
            ):
                raise ValueError("Unexpected step")
            if not prior <= step.revision <= len(self.events):
                raise ValueError("Out-of-order revision")
            additions = self.events[prior : step.revision]
            if step.status == 409:
                if additions:
                    raise ValueError("Rejected operation changed history")
            elif step.step == "sampled":
                if not additions or any(
                    not e.window or e.window.mode != "normal" for e in additions
                ):
                    raise ValueError("Unexpected observation group")
            elif len(additions) != 1 or not (
                additions[0].action == step.step
                or (step.step == "observe" and additions[0].action == "rollback")
            ):
                raise ValueError("History does not match request")
            prior = step.revision
        elapsed = 0
        for event in self.events:
            window = event.window
            if (window is not None) != (event.action in ("observe", "rollback")):
                raise ValueError("Observation evidence missing")
            if (event.reason is not None) != (event.action == "rollback"):
                raise ValueError("Unexpected rollback reason")
            if window:
                if window.mode != "critical":
                    elapsed += monitor.PERIOD
                if window.mode == "gap":
                    if window.candidate or window.baseline:
                        raise ValueError("Telemetry gap contains measurements")
                elif not window.candidate and not window.baseline:
                    raise ValueError("Missing measurements")
            if elapsed != event.elapsed_s:
                raise ValueError("Unexpected experiment clock")
        return self

    def observation(self) -> Observation:
        last = self.steps[-1]
        gap_index = next(
            (i for i, e in enumerate(self.events, 1) if e.window and e.window.mode == "gap"), None
        )
        return Observation(
            scenario=self.scenario,
            number=self.number,
            approval=self.steps[1].status,
            canary=self.steps[2].status,
            advances=tuple(s.status for s in self.steps if s.step == "advance"),
            routes=tuple(Route(percent=s.percent, served=s.served) for s in self.steps[2:]),
            generation=last.generation,
            rollback=any(e.reason == "incident" for e in self.events),
            stale=last.stale,
            gap=gap_index is not None,
            ready_before_gap=any(s.revision == gap_index - 1 and s.ready for s in self.steps)
            if gap_index
            else False,
        )


class Capture(Contract):
    protocol: Literal["sandbox-rollout-v1"]
    base_commit: Commit
    source: Hash
    period_s: Literal[300]
    synthetic_review: StrictBool
    accelerated_clock: StrictBool
    rows: tuple[Trial, ...]
    digest: Hash

    @model_validator(mode="after")
    def verify(self) -> Self:
        if not self.synthetic_review or not self.accelerated_clock:
            raise ValueError("Missing simulation metadata")
        plan = [(f, n) for n in range(1, ROUNDS + 1) for f in SCENARIOS]
        if [(r.scenario, r.number) for r in self.rows] != plan or len(
            {r.release_id for r in self.rows}
        ) != len(plan):
            raise ValueError("Missing, reordered or repeated trial")
        for row in self.rows:
            expected = (
                digest(["synthetic-sha", self.base_commit, row.number])[:40]
                if row.scenario == "sha"
                else self.base_commit
            )
            if row.commit != expected:
                raise ValueError("Unexpected build identity")
        if digest(self.model_dump(mode="json", exclude={"digest"})) != self.digest:
            raise ValueError("Rollout capture changed")
        return self


class Result(Contract):
    number: Number
    verdict: Verdict
    ready_before_gap: bool | None


class Summary(Contract):
    scenario: Scenario
    stats: RolloutStats
    results: tuple[Result, ...]


class Report(Contract):
    capture: Capture
    stats: RolloutStats
    summaries: tuple[Summary, ...]
    release_evidence: Literal[False] = False


def analyze(capture: Capture) -> Report:
    """Keep derived verdicts separate from the original downloadable evidence."""
    rows = tuple(t.observation() for t in capture.rows)
    summaries = []
    for scenario in SCENARIOS:
        group = tuple(r for r in rows if r.scenario == scenario)
        results = tuple(
            Result(
                number=r.number,
                verdict=assess(r),
                ready_before_gap=r.ready_before_gap if r.gap else None,
            )
            for r in group
        )
        summaries.append(Summary(scenario=scenario, stats=summarize(group), results=results))
    return Report(capture=capture, stats=summarize(rows), summaries=tuple(summaries))


@lru_cache(maxsize=1)
def report() -> Report:
    try:
        raw = gzip.decompress(files("rule_replay").joinpath("data/rollout.json.gz").read_bytes())
    except (OSError, EOFError, zlib.error) as exc:
        raise ValueError("Cannot read rollout evidence") from exc
    return analyze(Capture.model_validate(json.loads(raw)))
