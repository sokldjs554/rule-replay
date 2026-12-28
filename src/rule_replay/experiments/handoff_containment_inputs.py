"""Lab 79. Immutable inputs for a writer-scoped rollback of a 5% canary."""

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Literal

from rule_replay.experiments.handoff_attribution_inputs import (
    Snapshot,
    Ticket,
    validate_snapshot,
    validate_ticket,
)
from rule_replay.experiments.handoff_closure_inputs import validate_incident
from rule_replay.experiments.handoff_promotion_inputs import Route, validate_route


@dataclass(frozen=True)
class Stats:
    count: int
    errors: int
    p95_ns: int


@dataclass(frozen=True)
class Sample:
    operation: str = field(repr=False)
    route: Route
    slot: int
    critical: bool
    baseline: Stats | None
    candidate: Stats | None


@dataclass(frozen=True)
class Review:
    ticket: Ticket
    view: Snapshot | None
    samples: tuple[Sample, ...]


@dataclass(frozen=True)
class Plan:
    action: Literal["restore", "review", "watch"]
    reason: str
    slot: int | None = None


@dataclass(frozen=True)
class Undo:
    ticket: Ticket
    expected: Route


@dataclass(frozen=True)
class Attempt:
    plan: Plan
    outcome: Literal["skipped", "applied", "conflict", "mismatch", "locked", "unknown"]


Restore = Callable[[Undo], Route | None]
Recover = Callable[[Review, Restore], Attempt]


def _natural(value: int, minimum: int = 0) -> None:
    if type(value) is not int or value < minimum:
        raise ValueError("관측 순번과 측정값의 범위를 확인하세요.")


def validate_review(review: Review) -> None:
    """Keep duplicate, reordered and conflicting evidence for the submitted policy."""
    if not isinstance(review, Review) or not isinstance(review.samples, tuple):
        raise ValueError("복구 심사 입력과 관측 목록을 확인하세요.")
    validate_ticket(review.ticket)
    expected = review.ticket.change.expected
    if expected.generation + 1 >= 2**62 or expected.revision + 2 >= 2**62:
        raise ValueError("복구 후 세대 또는 개정 번호가 범위를 벗어납니다.")
    if review.view is not None:
        validate_snapshot(review.view)
    for sample in review.samples:
        if not isinstance(sample, Sample) or type(sample.critical) is not bool:
            raise ValueError("관측 자료와 중대 장애 표시를 확인하세요.")
        validate_incident(sample.operation)
        validate_route(sample.route)
        _natural(sample.slot)
        for stats in (sample.baseline, sample.candidate):
            if stats is None:
                continue
            if not isinstance(stats, Stats):
                raise ValueError("관측 통계를 확인하세요.")
            _natural(stats.count, 1)
            _natural(stats.errors)
            _natural(stats.p95_ns)
            if stats.errors > stats.count:
                raise ValueError("오류 수가 관측 수보다 큽니다.")
