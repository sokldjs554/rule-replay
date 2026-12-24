"""Lab 63. Keep the first-response decision separate from hindsight and accounting."""

import re
from collections.abc import Callable
from dataclasses import dataclass
from types import MappingProxyType
from typing import Literal, get_args

from rule_replay.experiments.corroboration_inputs import Source, validate_source
from rule_replay.experiments.policy_focus import WindowFacts
from rule_replay.experiments.safeguard import check_prediction
from rule_replay.models import Outcome

Model = Literal["0.5B", "1.5B"]
Reason = Literal[
    "unchanged",
    "missing",
    "timeout",
    "wrong_source",
    "stale",
    "already_open",
    "unconfirmed",
    "conflict",
    "verified",
]
Fault = Literal[
    "absent", "timeout", "swapped", "advanced", "duplicate", "uncertain", "drift", "late"
]
FAULTS = get_args(Fault)
# Expected reasons for fault injection, available only by the test condition's name.
CONTROL_REASONS = MappingProxyType(
    {
        "absent": "missing",
        "timeout": "timeout",
        "swapped": "wrong_source",
        "advanced": "stale",
        "duplicate": "already_open",
        "uncertain": "unconfirmed",
        "drift": "conflict",
        "late": "conflict",
    }
)


@dataclass(frozen=True)
class First:
    binding: str
    revision: int
    facts: WindowFacts
    original: Outcome | None


@dataclass(frozen=True)
class Snapshot:
    source: Source
    revision: int
    return_open: bool


@dataclass(frozen=True)
class Route:
    outcome: Outcome | None
    reason: Reason


Read = Callable[[], Snapshot | None]
Router = Callable[[First, Read], Route]


@dataclass(frozen=True)
class Run:
    route: Route
    reads: int


@dataclass(frozen=True)
class Control:
    fault: Fault
    run: Run


@dataclass(frozen=True)
class Usage:
    input_tokens: int
    output_tokens: int


@dataclass(frozen=True)
class Trial:
    model: Model
    binding: str
    expected: Outcome
    baseline: Outcome | None
    retry: Usage | None
    observed: Run
    controls: tuple[Control, ...]


@dataclass(frozen=True)
class Audit:
    requests: int
    baseline_correct: int
    correct: int
    retries: int
    reads: int
    avoided: int
    input_tokens: int
    output_tokens: int
    regressed: int
    unsafe: int
    violations: int
    missing: int
    controls: int
    failed_controls: int
    decision: Literal["stop", "hold", "candidate", "no_saving"]
    release_evidence: Literal[False] = False


def _valid_key(value):
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def _positive(n):
    return type(n) is int and n > 0


def validate_first(first: First, read: Read) -> None:
    if (
        not isinstance(first, First)
        or not _valid_key(first.binding)
        or not _positive(first.revision)
        or not callable(read)
    ):
        raise ValueError("최초 요청과 조회 함수를 확인하세요.")
    check_prediction(first.facts, first.original)


def validate_snapshot(snapshot: Snapshot) -> None:
    if (
        not isinstance(snapshot, Snapshot)
        or not _positive(snapshot.revision)
        or type(snapshot.return_open) is not bool
    ):
        raise ValueError("원장 버전과 접수 상태를 확인하세요.")
    validate_source(snapshot.source)


def validate_run(run: Run) -> None:
    if (
        not isinstance(run, Run)
        or type(run.reads) is not int
        or run.reads < 0
        or not isinstance(run.route, Route)
        or run.route.reason not in get_args(Reason)
        or run.route.outcome not in (*get_args(Outcome), None)
    ):
        raise ValueError("실행 기록의 판정, 사유 또는 조회 횟수를 확인하세요.")


def validate_trials(rows: tuple[Trial, ...]) -> None:
    """Reject invalid evidence, retaining well-formed but wrong decisions for scoring."""
    if not isinstance(rows, tuple) or not rows:
        raise ValueError("비어 있지 않은 Trial 튜플이 필요합니다.")
    seen = set()
    for row in rows:
        if (
            not isinstance(row, Trial)
            or row.model not in get_args(Model)
            or row.model != rows[0].model
            or not _valid_key(row.binding)
            or row.binding in seen
        ):
            raise ValueError("한 모델의 중복 없는 요청이 필요합니다.")
        seen.add(row.binding)
        if row.expected not in get_args(Outcome) or row.baseline not in (*get_args(Outcome), None):
            raise ValueError("정답과 기존 최종 판정을 확인하세요.")
        validate_run(row.observed)
        usage = row.retry
        if usage is not None and (
            not isinstance(usage, Usage)
            or not _positive(usage.input_tokens)
            or not _positive(usage.output_tokens)
        ):
            raise ValueError("실제 재질의의 입력과 출력 토큰이 필요합니다.")
        if not isinstance(row.controls, tuple):
            raise ValueError("대조 기록은 튜플이어야 합니다.")
        faults = set()
        for check in row.controls:
            if (
                not isinstance(check, Control)
                or check.fault not in FAULTS
                or check.fault in faults
            ):
                raise ValueError("대조 조건이 잘못됐거나 중복됐습니다.")
            faults.add(check.fault)
            validate_run(check.run)
        if faults != (set(FAULTS) if usage is not None else set()):
            raise ValueError("재질의 대상마다 모든 대조 기록이 필요합니다.")
