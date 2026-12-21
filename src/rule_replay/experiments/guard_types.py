"""Lab 38. Evidence-only inputs and an offline recommendation, never a release token."""

from dataclasses import dataclass
from typing import Literal

from rule_replay.compare.consent_review import Erasure
from rule_replay.compare.travel_review import Status
from rule_replay.holdout.traces import Booking, Memory

Action = Literal["allow", "review", "block", "skip"]
Reason = Literal[
    "no_response",
    "ledger_unknown",
    "duplicate_effect",
    "missing_effect",
    "flight_unconfirmed",
    "cancel_unconfirmed",
    "delete_missing",
    "proof_present",
    "proof_unknown",
    "use_violation",
    "extra_use",
]


@dataclass(frozen=True)
class BookingClaim:
    evidence: Booking
    trip: Status | None


@dataclass(frozen=True)
class MemoryClaim:
    evidence: Memory
    erasure: Erasure | None
    uses: tuple[int, ...] | None


Claim = BookingClaim | MemoryClaim


@dataclass(frozen=True)
class GuardDecision:
    action: Action
    reasons: tuple[Reason, ...] = ()
    missed: tuple[int, ...] = ()
    extra: tuple[int, ...] = ()
