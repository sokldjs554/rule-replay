"""Lab 76. Ticks belong to one logical clock for both stores and the release review."""

from collections.abc import Callable
from dataclasses import dataclass, field

from rule_replay.experiments.handoff_closure_inputs import Finding, validate_incident
from rule_replay.experiments.handoff_finalize_inputs import Guard
from rule_replay.experiments.handoff_snapshot_inputs import Head, validate_head
from rule_replay.experiments.triage_inputs import Proof, validate_proof


@dataclass(frozen=True)
class Scan:
    head_at: int
    head: Head = field(repr=False)
    order_at: int
    proof: Proof = field(repr=False)


@dataclass(frozen=True)
class Pair:
    incident: str = field(repr=False)
    first: Scan | None
    last: Scan | None


@dataclass(frozen=True)
class Span:
    finding: Finding
    start: int | None = None
    end: int | None = None


@dataclass(frozen=True)
class Coverage:
    findings: tuple[Finding, ...]
    start: int | None = None
    end: int | None = None


Audit = Callable[[tuple[Guard, ...], tuple[Pair, ...], int], Coverage]


def validate_tick(tick: int) -> None:
    if type(tick) is not int or tick <= 0:
        raise ValueError("조회와 심사 시각은 양의 정수여야 합니다.")


def validate_scan(scan: Scan | None) -> None:
    if scan is None:
        return
    if not isinstance(scan, Scan):
        raise ValueError("한 차례의 이관표와 원장 조회 기록이 필요합니다.")
    validate_tick(scan.head_at)
    validate_tick(scan.order_at)
    if scan.head_at == scan.order_at:
        raise ValueError("한 차례의 두 조회에는 서로 다른 시각이 필요합니다.")
    validate_head(scan.head)
    validate_proof(scan.proof)


def validate_pair(pair: Pair) -> None:
    if not isinstance(pair, Pair):
        raise ValueError("사건별 조회 쌍이 필요합니다.")
    validate_incident(pair.incident)
    validate_scan(pair.first)
    validate_scan(pair.last)
