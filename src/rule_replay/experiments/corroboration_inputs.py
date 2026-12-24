"""Lab 59. Only an opaque binding, source timestamps, policy terms and observed outputs."""

import re
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Literal, get_args

from rule_replay.experiments.policy_focus import WindowFacts
from rule_replay.experiments.retry_policy import reconsider
from rule_replay.experiments.safeguard import check_prediction
from rule_replay.models import Outcome, Transition

Reason = Literal[
    "unchanged", "missing_source", "wrong_source", "unconfirmed", "conflict", "corroborated"
]


@dataclass(frozen=True)
class Trace:
    binding: str
    facts: WindowFacts
    original: Outcome | None
    called: bool
    reply: Outcome | None
    shadow: Outcome | None


@dataclass(frozen=True)
class Source:
    binding: str
    purchase: datetime
    receipt: datetime
    requested: datetime
    effective_from: date
    transition: Transition
    anchor: Literal["purchase", "receipt"]
    unit: Literal["calendar_day", "elapsed_hour"]
    limit: int
    inclusive: bool


@dataclass(frozen=True)
class Proposal:
    outcome: Outcome | None
    reason: Reason


def _binding(value: str) -> bool:
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def validate_source(source: Source) -> None:
    """Validate raw values only. Applicability and duration are the learner's task."""
    if not isinstance(source, Source) or not _binding(source.binding):
        raise ValueError("근거 형식이나 연결 키를 확인하세요.")
    times = (source.purchase, source.receipt, source.requested)
    if any(not isinstance(t, datetime) or t.utcoffset() is None for t in times):
        raise ValueError("시간대가 포함된 시각이 필요합니다.")
    purchase, receipt, requested = (t.astimezone(UTC) for t in times)
    if not purchase <= receipt <= requested:
        raise ValueError("구매, 수령, 신청 순서를 확인하세요.")
    if (
        type(source.effective_from) is not date
        or source.transition not in get_args(Transition)
        or source.anchor not in ("purchase", "receipt")
        or source.unit not in ("calendar_day", "elapsed_hour")
        or type(source.limit) is not int
        or not 1 <= source.limit <= 9999
        or type(source.inclusive) is not bool
    ):
        raise ValueError("조항 또는 시행 조건을 확인하세요.")


def validate_trace(trace: Trace) -> None:
    """Reject impossible histories, including a hidden, extra or omitted call."""
    if (
        not isinstance(trace, Trace)
        or not _binding(trace.binding)
        or type(trace.called) is not bool
        or (not trace.called and trace.reply is not None)
    ):
        raise ValueError("실행 기록 형식이나 호출 여부를 확인하세요.")
    check_prediction(trace.facts, trace.reply)
    check_prediction(trace.facts, trace.shadow)
    calls = []

    def ask():
        calls.append(trace.reply)
        return trace.reply

    previous = reconsider(trace.facts, trace.original, ask)
    if previous != trace.shadow or len(calls) != int(trace.called):
        raise ValueError("이전 처리와 일치하지 않는 실행 기록입니다.")
