"""Paired inputs for lab 49. Only public development cases are eligible."""

from dataclasses import dataclass
from typing import Literal

from rule_replay import store
from rule_replay.experiments.policy_capture import Capture
from rule_replay.experiments.policy_pairs import PolicyPair, pairs, recorded
from rule_replay.policy.document import digest

Version = Literal["v7", "v8"]
Approval = Literal["recovered", "still_missed", "kept", "lost", "not_eligible", "unknown"]
Action = Literal["block", "hold", "candidate"]

FOCUSED = {
    "0.5B": (
        "policy_focus_05",
        "1b91b5143b3b1ae222739cd119b79bda640ff5e204df9cadf25ae34592812142",
    ),
    "1.5B": (
        "policy_focus_15",
        "96560da54812f34162eb14909e2d91f242e0eaeb244704b53d33c16a93bb3001",
    ),
}


@dataclass(frozen=True)
class Trial:
    before: PolicyPair
    after: PolicyPair


@dataclass(frozen=True)
class Effect:
    approval: Approval
    unsafe_after: bool | None
    new_unsafe: bool | None
    lost_versions: tuple[Version, ...]
    missing_versions: tuple[Version, ...]


@dataclass(frozen=True)
class RepairSummary:
    recoverable: int
    recovered: tuple[str, ...]
    recovery_rate: float | None
    unsafe_after: tuple[str, ...]
    new_unsafe: tuple[str, ...]
    regressed: tuple[str, ...]
    incomplete: tuple[str, ...]
    action: Action


def focused_capture(model: str) -> Capture:
    if model not in FOCUSED:
        raise ValueError("지원하지 않는 모델입니다.")
    name, fingerprint = FOCUSED[model]
    capture = Capture.model_validate_json(store.data_file(name))
    if digest(capture.model_dump(mode="json")) != fingerprint:
        raise ValueError("공개한 변경 입력 응답 기록이 변경됐습니다.")
    return capture


def recorded_trials(model: str) -> tuple[Trial, ...]:
    """Check both prompt plans separately and match the same model by order ID."""
    capture = focused_capture(model)
    focused = pairs(capture, model, focused=True)
    small, large = recorded()
    previous = small if model == "0.5B" else large
    by_id = {row.case_id: row for row in focused}
    if len(by_id) != len(focused) or by_id.keys() != {row.case_id for row in previous}:
        raise ValueError("비교할 주문 목록이 다릅니다.")
    return tuple(Trial(row, by_id[row.case_id]) for row in previous)
