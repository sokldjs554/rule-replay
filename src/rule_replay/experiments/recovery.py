"""Read a frozen local failure experiment. No fault injection in the service."""

import json
from functools import lru_cache
from typing import Annotated, Literal, Self

from pydantic import Field, StrictBool, StrictInt, model_validator

from rule_replay import store
from rule_replay.models import Contract
from rule_replay.policy.document import digest

Fault = Literal["crash", "disconnect", "timeout", "duplicate"]
FAULTS: tuple[Fault, ...] = ("crash", "disconnect", "timeout", "duplicate")
TRIALS = 30
TARGET_US = 120_000_000
Count = Annotated[StrictInt, Field(ge=0)]
Hash = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]


class Observation(Contract):
    """One inspection, including unsuccessful or unconfirmed outcomes in exercises."""

    fault: Fault
    number: Annotated[StrictInt, Field(ge=1, le=TRIALS)]
    detected_us: Count
    checked_us: Count
    tickets: Count
    results: Count
    state: Literal["completed", "failed", "unknown"]

    @model_validator(mode="after")
    def ordered(self) -> Self:
        if self.checked_us < self.detected_us:
            raise ValueError("Inspection precedes detection")
        return self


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


class Report(Contract):
    capture: Capture
    target_us: int = TARGET_US
    release_evidence: Literal[False] = False


@lru_cache(maxsize=1)
def report() -> Report:
    return Report(capture=Capture.model_validate(json.loads(store.data_file("recovery"))))
