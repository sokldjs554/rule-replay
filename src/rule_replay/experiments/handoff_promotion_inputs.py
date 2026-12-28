"""Lab 77. Bind immutable input evidence to the existing release gate."""

import math
from collections.abc import Callable
from dataclasses import asdict, dataclass, field, replace
from typing import Literal, get_args

from rule_replay.experiments.handoff_closure_inputs import validate_incident
from rule_replay.experiments.handoff_cutoff_inputs import Pair, validate_pair, validate_tick
from rule_replay.experiments.handoff_finalize_inputs import Guard, validate_guard
from rule_replay.policy.document import digest
from rule_replay.release.gate import Approval, Check, Decision, Request


@dataclass(frozen=True)
class Evidence:
    roster: tuple[str, ...] = field(repr=False)
    guards: tuple[Guard, ...] = field(repr=False)
    rows: tuple[Pair, ...] = field(repr=False)
    cutoff: int


@dataclass(frozen=True)
class Review:
    evidence: Evidence
    request: Request = field(repr=False)


@dataclass(frozen=True)
class Route:
    bundle: str = field(repr=False)
    generation: int
    revision: int
    percent: int


@dataclass(frozen=True)
class Change:
    expected: Route
    approval: Approval = field(repr=False)
    checked_at: int


@dataclass(frozen=True)
class Attempt:
    decision: Decision
    outcome: Literal[
        "denied", "stale", "active", "applied", "conflict", "locked", "unknown", "mismatch"
    ]


Switch = Callable[[Change], Route | None]
Promote = Callable[[Review, Route, Switch], Attempt]


def _number(value, minimum=0):
    if type(value) is not int or not minimum <= value < 2**62:
        raise ValueError("시각, 세대 또는 개정 번호를 확인하세요.")


def _name(value):
    if not isinstance(value, str) or not value or value != value.strip():
        raise ValueError("작성자와 검토자 이름을 확인하세요.")


def validate_route(route: Route) -> None:
    if (
        not isinstance(route, Route)
        or type(route.percent) is not int
        or route.percent not in (0, 5, 25, 100)
    ):
        raise ValueError("배포 상태와 비율을 확인하세요.")
    validate_incident(route.bundle)
    _number(route.generation, 1)
    _number(route.revision, 1)


def validate_approval(approval: Approval) -> None:
    if not isinstance(approval, Approval):
        raise ValueError("승인 기록이 필요합니다.")
    validate_incident(approval.bundle)
    _number(approval.generation, 1)
    _name(approval.reviewer)
    _number(approval.approved_at)


def validate_change(change: Change) -> None:
    if not isinstance(change, Change):
        raise ValueError("전환 요청 형식을 확인하세요.")
    validate_route(change.expected)
    validate_approval(change.approval)
    _number(change.checked_at)


def _validate(e: Evidence, q: Request) -> None:
    if not isinstance(e, Evidence) or not isinstance(q, Request):
        raise ValueError("실습 76의 근거와 배포 요청이 필요합니다.")
    validate_tick(e.cutoff)
    if (
        not all(isinstance(v, tuple) for v in (e.roster, e.guards, e.rows))
        or not e.roster
        or not e.guards
    ):
        raise ValueError("기준 명단과 종결 주장 및 조회 자료를 확인하세요.")
    for key in e.roster:
        validate_incident(key)
    for g in e.guards:
        validate_guard(g)
    for row in e.rows:
        validate_pair(row)
    keys = {g.ticket.incident for g in e.guards}
    rows = {r.incident for r in e.rows}
    if (
        len(set(e.roster)) != len(e.roster)
        or len(keys) != len(e.guards)
        or len({g.binding for g in e.guards}) != len(e.guards)
        or len(rows) != len(e.rows)
        or not rows <= keys <= set(e.roster)
    ):
        raise ValueError("중복되거나 명단에서 벗어난 사건입니다.")
    _number(q.generation, 1)
    _number(q.now)
    _name(q.author)
    if q.approval is not None:
        validate_approval(q.approval)
    if any(
        v not in get_args(Check)
        for v in (
            q.required_change,
            q.forbidden_write,
            q.privacy,
            q.false_completion,
            q.known_critical,
        )
    ):
        raise ValueError("안전 검사 값을 확인하세요.")
    if any(type(v) is not bool for v in (q.complete, q.policy_confirmed, q.sufficient_sample)):
        raise ValueError("완료, 정책 확인, 표본 조건은 bool이어야 합니다.")
    v = q.lower_bound
    if v is not None and (type(v) not in (float, int) or not -1 <= v <= 1 or not math.isfinite(v)):
        raise ValueError("구간 하한을 확인하세요.")


def bind(evidence: Evidence, request: Request) -> Review:
    """Identify evidence, author and checks. Arrival order and approval time may vary."""
    _validate(evidence, request)
    ordered = replace(evidence, rows=tuple(sorted(evidence.rows, key=lambda r: r.incident)))
    facts = replace(request, bundle="", generation=0, now=0, approval=None)
    key = digest(["handoff-promotion-77", asdict(ordered), asdict(facts)])
    return Review(evidence, replace(request, bundle=key))


def validate_review(review: Review) -> None:
    if not isinstance(review, Review) or bind(review.evidence, review.request) != review:
        raise ValueError("심사 자료와 배포 요청의 묶음이 다릅니다.")
