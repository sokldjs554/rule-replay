"""Read the fixed four paired sandbox replays without grading them or executing a release."""

import json
from dataclasses import dataclass
from importlib.resources import files
from typing import Literal, Self

from pydantic import Field, StrictBool, StrictInt, model_validator

from rule_replay.experiments import rollout
from rule_replay.experiments.followup_inputs import checkpoints
from rule_replay.experiments.rollout_stats import Version
from rule_replay.models import Contract, Key
from rule_replay.policy.document import digest
from rule_replay.release import gate, monitor

DIGEST = "f37555c6b0241421e609f1b3e247ec2255a9ffc5e181505587f6967b235b0001"
BUCKETS = (0, 10, 99)
Kind = Literal["initial", "control", "gap", "errors"]
Outcome = Literal["advanced", "blocked", "restored", "unsafe", "incomplete"]


@dataclass(frozen=True)
class State:
    revision: int
    percent: int
    served: tuple[Version, Version, Version]
    generation: int
    decision: gate.Status
    stale: bool
    ready: bool


@dataclass(frozen=True)
class Attempt:
    kind: Kind
    before: State
    after: State
    status: Literal[200, 409]
    event: Literal["observe", "rollback"]
    reason: Literal["incident"] | None


@dataclass(frozen=True)
class Contrast:
    initial: Attempt
    shared: State
    control: Attempt
    gap: Attempt
    errors: Attempt


@dataclass(frozen=True)
class Audit:
    gap: Literal["isolated", "incomplete", "unsafe"]
    recovery: Literal["restored", "incomplete", "unsafe"]


class Snapshot(Contract):
    step: Literal["sampled", "advance"]
    status: Literal[200, 409]
    revision: StrictInt = Field(ge=1)
    percent: Literal[0, 5, 25, 100]
    served: tuple[Version, Version, Version]
    generation: Literal[1, 2]
    decision: gate.Status
    reasons: tuple[gate.Reason, ...]
    stale: StrictBool
    ready: StrictBool

    def state(self) -> State:
        return State(
            self.revision,
            self.percent,
            self.served,
            self.generation,
            self.decision,
            self.stale,
            self.ready,
        )


class RequestRecord(Contract):
    before: Snapshot
    after: Snapshot
    event: Literal["observe", "rollback"]
    reason: Literal["incident"] | None

    @model_validator(mode="after")
    def check_steps(self) -> Self:
        if (self.before.step, self.before.status, self.after.step) != ("sampled", 200, "advance"):
            raise ValueError("Unexpected order of sandbox requests")
        return self

    def attempt(self, kind: Kind) -> Attempt:
        return Attempt(
            kind,
            self.before.state(),
            self.after.state(),
            self.after.status,
            self.event,
            self.reason,
        )


class Record(Contract):
    case: Key
    release_id: str = Field(pattern="^[0-9a-f]{32}$")
    prefix: rollout.Hash
    initial: RequestRecord
    error_window: monitor.Window
    errors: RequestRecord
    seventh: monitor.Window
    shared: Snapshot
    gap_window: monitor.Window
    gap: RequestRecord
    control_window: monitor.Window
    control: RequestRecord

    def contrast(self) -> Contrast:
        return Contrast(
            self.initial.attempt("initial"),
            self.shared.state(),
            self.control.attempt("control"),
            self.gap.attempt("gap"),
            self.errors.attempt("errors"),
        )


class Capture(Contract):
    protocol: Literal["canary-contrast-v1"]
    base_commit: rollout.Commit
    source: rollout.Hash
    archive: rollout.Hash
    period_s: StrictInt
    synthetic_review: Literal[True]
    accelerated_clock: Literal[True]
    release_evidence: Literal[False]
    conversations: tuple[Key, Key, Key]
    rows: tuple[Record, ...]
    digest: rollout.Hash

    @model_validator(mode="after")
    def validate_source(self) -> Self:
        archive = rollout.report().capture
        if self.archive != archive.digest or self.period_s != monitor.PERIOD:
            raise ValueError("Unrelated rollout archive or clock")
        if tuple(map(monitor.recorded_bucket, self.conversations)) != BUCKETS:
            raise ValueError("Unexpected probe buckets")
        selected = {k for k, p in checkpoints().items() if p.original_verdict == "incomplete"}
        trials = {f"{r.scenario}-{r.number:02}": r for r in archive.rows}
        if (
            len(self.rows) != 4
            or {r.case for r in self.rows} != selected
            or len({r.release_id for r in self.rows}) != 4
        ):
            raise ValueError("Expected four distinct incomplete trials")
        for row in self.rows:
            windows = [e.window.model_dump() for e in trials[row.case].events if e.window]
            if row.prefix != digest(windows[: monitor.MIN_WINDOWS]):
                raise ValueError("Archived measurements differ")
            if (row.shared.step, row.shared.status) != ("sampled", 200):
                raise ValueError("Missing shared checkpoint")
            for window, slot, mode in (
                (row.error_window, 7, "errors"),
                (row.seventh, 7, "normal"),
                (row.control_window, 8, "normal"),
                (row.gap_window, 8, "gap"),
            ):
                if (window.slot, window.mode, window.percent) != (slot, mode, 5):
                    raise ValueError("Incorrect sandbox branch")
                if mode == "gap":
                    if window.baseline or window.candidate:
                        raise ValueError("Unexpected telemetry in gap")
                elif not (
                    window.baseline
                    and window.candidate
                    and window.baseline.count + window.candidate.count == 1200
                ):
                    raise ValueError("Incomplete batch")
                if monitor.degraded(window.baseline, window.candidate) != window.degraded:
                    raise ValueError("Inconsistent degradation flag")
        if (
            self.digest != DIGEST
            or digest(self.model_dump(mode="json", exclude={"digest"})) != DIGEST
        ):
            raise ValueError("Changed sandbox capture")
        return self


def capture() -> Capture:
    path = files("rule_replay").joinpath("data/canary_contrast.json")
    return Capture.model_validate(json.loads(path.read_bytes()))


def contrasts() -> dict[str, Contrast]:
    return {row.case: row.contrast() for row in capture().rows}
