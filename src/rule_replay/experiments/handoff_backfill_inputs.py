"""Lab 73. A single source read returns a watermark and requested notices together."""

from collections.abc import Callable
from dataclasses import dataclass, field

from rule_replay.experiments.handoff_closure_inputs import (
    Finding,
    History,
    Update,
    validate_history,
)
from rule_replay.experiments.triage_inputs import Read

MAX_REPORTS = 32


@dataclass(frozen=True)
class Patch:
    through: int | None
    updates: tuple[Update, ...] = field(repr=False)


Fetch = Callable[[str, tuple[int, ...]], Patch]
Restore = Callable[[History, int, Fetch, Read], Finding]


def validate_request(history: History, limit: int) -> None:
    validate_history(history)
    if type(limit) is not int or not 0 <= limit <= MAX_REPORTS:
        raise ValueError("누락 보고 조회 한도는 0부터 32까지의 정수입니다.")


def validate_patch(history: History, patch: Patch) -> None:
    """Check shape only. Source changes and ticket mismatches are real observations."""
    if not isinstance(patch, Patch):
        raise ValueError("보고 원본의 응답 형식을 확인하세요.")
    validate_history(History(history.event, patch.through, patch.updates))
