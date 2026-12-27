"""Read-only inputs. A store stamp advances on every ticket mutation, including clear/set."""

from collections.abc import Callable
from dataclasses import dataclass, field

from rule_replay.experiments.handoff_closure_inputs import Finding
from rule_replay.experiments.handoff_finalize_inputs import Guard
from rule_replay.experiments.handoff_inputs import Notice, validate_notice
from rule_replay.experiments.triage_inputs import Proof


@dataclass(frozen=True)
class Head:
    stamp: int
    latest: Notice = field(repr=False)
    through: int
    closed_at: int | None


ReadHead = Callable[[str], Head | None]
ReadOrder = Callable[[str], Proof | None]
Audit = Callable[[Guard, ReadHead, ReadOrder], Finding]


def validate_head(head: Head) -> None:
    """Shape only. A valid but stale marker must reach the learner's check."""
    if not isinstance(head, Head) or not isinstance(head.latest, Notice):
        raise ValueError("이관 저장소의 응답을 확인하세요.")
    for value in (head.stamp, head.through):
        if type(value) is not int or value <= 0:
            raise ValueError("변경 번호와 보고 순번은 양의 정수여야 합니다.")
    if head.closed_at is not None and (type(head.closed_at) is not int or head.closed_at <= 0):
        raise ValueError("종결 순번을 확인하세요.")
    validate_notice(head.latest)
