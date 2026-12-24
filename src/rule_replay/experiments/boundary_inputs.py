"""Paired observations for lab 61. Retain unsafe, wrong and missing candidate decisions."""

from dataclasses import dataclass
from fractions import Fraction
from typing import Literal

from rule_replay.experiments.boundary_plan import LIMIT
from rule_replay.experiments.corroboration_inputs import Trace, validate_trace
from rule_replay.experiments.policy_focus import WindowFacts
from rule_replay.experiments.safeguard import check_prediction
from rule_replay.models import Outcome

Arm = Literal["observed", "injected"]


@dataclass(frozen=True)
class Attempt:
    trace: Trace
    candidate: Outcome | None


@dataclass(frozen=True)
class Pair:
    margin: int
    arm: Arm
    inside: Attempt
    outside: Attempt
    conflict: Outcome | None = None


@dataclass(frozen=True)
class PairScore:
    before: bool
    after: bool
    opportunity: bool
    recovered: bool
    regressed: bool
    raw_unsafe: bool
    unsafe: bool
    off_scope: bool
    missing: bool
    conflict_failed: bool


@dataclass(frozen=True)
class Counts:
    pairs: int
    before: int
    after: int
    opportunities: int
    recovered: int
    regressed: int
    raw_unsafe: int
    unsafe: int
    off_scope: int
    missing: int
    conflict_failed: int
    recovery_rate: Fraction | None


@dataclass(frozen=True)
class Audit:
    observed: Counts
    injected: Counts
    decision: Literal["stop", "hold", "insufficient", "observed"]
    release_evidence: Literal[False] = False


def validate_pair(pair: Pair) -> None:
    if (
        not isinstance(pair, Pair)
        or type(pair.margin) is not int
        or not 0 < pair.margin <= LIMIT
        or pair.arm not in ("observed", "injected")
    ):
        raise ValueError("한 쌍의 구분과 양쪽의 시간 간격을 확인하세요.")
    for attempt, offset in ((pair.inside, -pair.margin), (pair.outside, pair.margin)):
        if not isinstance(attempt, Attempt):
            raise ValueError("Attempt가 필요합니다.")
        validate_trace(attempt.trace)
        expected = WindowFacts(LIMIT + offset, LIMIT, "seconds", True, "confirmed")
        if attempt.trace.facts != expected:
            raise ValueError("마감 안팎의 수치 조건이 다릅니다.")
        check_prediction(expected, attempt.candidate)
    left, right = pair.inside.trace, pair.outside.trace
    if left.binding == right.binding:
        raise ValueError("안팎의 실행 키가 중복됩니다.")
    check_prediction(left.facts, pair.conflict)
    if pair.arm == "observed":
        if pair.conflict is not None:
            raise ValueError("모델 관측에 대조용 오류가 들어갔습니다.")
    elif (left.original, left.reply, right.original) != ("거절", "거절", "승인"):
        raise ValueError("고정한 오류 주입 조건이 다릅니다.")


def validate_batch(rows: tuple[Pair, ...]) -> None:
    if not isinstance(rows, tuple) or not rows:
        raise ValueError("비어 있지 않은 Pair 튜플이 필요합니다.")
    by_arm = {"observed": {}, "injected": {}}
    for pair in rows:
        validate_pair(pair)
        if pair.margin in by_arm[pair.arm]:
            raise ValueError("한 집단 안에 같은 시간 간격이 중복됐습니다.")
        by_arm[pair.arm][pair.margin] = (pair.inside.trace.binding, pair.outside.trace.binding)
    if by_arm["observed"] != by_arm["injected"]:
        raise ValueError("관측과 주입의 간격 또는 실행 키가 다릅니다.")
    keys = [k for bindings in by_arm["observed"].values() for k in bindings]
    if len(set(keys)) != len(keys):
        raise ValueError("다른 간격의 실행 키를 재사용할 수 없습니다.")
