"""Read a frozen local failure experiment. No fault injection in the service."""

import json
from functools import lru_cache
from typing import Annotated, Literal, Self

from pydantic import Field, StrictBool, model_validator

from rule_replay import store
from rule_replay.experiments.recovery_stats import (
    FAULTS,
    TARGET_US,
    TRIALS,
    Count,
    Fault,
    Observation,
    RecoveryStats,
    summarize,
)
from rule_replay.models import Contract
from rule_replay.policy.document import digest

Hash = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]


class Trial(Observation):
    job: Hash
    operation: Hash
    ready_us: Count
    initial_state: Literal["running", "retry", "completed"]
    initial_results: Count
    initial_tickets: Count
    attempts: Count
    stale_accepted: StrictBool

    @model_validator(mode="after")
    def evidence(self) -> Self:
        key = f"{self.fault}-{self.number}"
        if self.job != digest([store.PROJECT, "job", key]) or self.operation != digest(
            [key, "v8", "ticket"]
        ):
            raise ValueError("Unexpected trial identity")
        if not self.detected_us <= self.ready_us <= self.checked_us:
            raise ValueError("Invalid recovery sequence")
        # This version records completed runs only. Partial experiments never qualify.
        expected = {
            "crash": ("running", 0, 2),
            "disconnect": ("running", 0, 2),
            "timeout": ("retry", 0, 2),
            "duplicate": ("completed", 1, 1),
        }
        if (self.initial_state, self.initial_results, self.attempts) != expected[self.fault]:
            raise ValueError("Unexpected attempt history")
        if (self.initial_tickets, self.tickets, self.results, self.state, self.stale_accepted) != (
            1,
            1,
            1,
            "completed",
            False,
        ):
            raise ValueError("Ledger or completion fence mismatch")
        return self


class Capture(Contract):
    protocol: Literal["recovery-sqlite-v1"]
    lease_s: Literal[30]
    timeout_ms: Literal[50]
    poll_ms: Literal[100]
    python: str
    sqlite: str
    system: str
    rows: tuple[Trial, ...]
    digest: Hash

    @model_validator(mode="after")
    def verify(self) -> Self:
        plan = [(f, n) for n in range(1, TRIALS + 1) for f in FAULTS]
        if [(r.fault, r.number) for r in self.rows] != plan:
            raise ValueError("Incomplete or reordered experiment")
        if digest(self.model_dump(mode="json", exclude={"digest"})) != self.digest:
            raise ValueError("Changed recovery capture")
        return self


class Summary(Contract):
    fault: Fault
    stats: RecoveryStats
    detection_trial: int
    recovery_trial: int
    after_detection_trial: int


def summary(fault: Fault, capture: Capture) -> Summary:
    # Capture guarantees 30 verified trials per fault in increasing trial order.
    # Link each time independently to its first occurrence, including ties.
    rows = tuple(r for r in capture.rows if r.fault == fault)
    stats = summarize(rows)
    return Summary(
        fault=fault,
        stats=stats,
        detection_trial=next(r.number for r in rows if r.detected_us == stats.detection_p95_us),
        recovery_trial=next(r.number for r in rows if r.checked_us == stats.recovery_p95_us),
        after_detection_trial=next(
            r.number for r in rows if r.checked_us - r.detected_us == stats.after_detection_p95_us
        ),
    )


class Report(Contract):
    capture: Capture
    summaries: tuple[Summary, ...]
    target_us: int = TARGET_US
    release_evidence: Literal[False] = False


@lru_cache(maxsize=1)
def report() -> Report:
    capture = Capture.model_validate(json.loads(store.data_file("recovery")))
    return Report(capture=capture, summaries=tuple(summary(f, capture) for f in FAULTS))
