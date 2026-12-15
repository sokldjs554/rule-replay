"""Practice 08. Evaluate a single sandbox release request. No deployment side effects."""

from dataclasses import dataclass
from typing import Literal

Status = Literal["block", "hold", "expired", "pass"]
Check = Literal["ok", "violation", "unknown"]
Reason = Literal[
    "required_change",
    "forbidden_write",
    "privacy",
    "false_completion",
    "known_critical",
    "incomplete",
    "policy",
    "sample",
    "interval",
    "approval",
    "bundle",
    "generation",
    "reviewer",
    "expired",
]


@dataclass(frozen=True)
class Approval:
    bundle: str
    generation: int
    reviewer: str
    approved_at: int


@dataclass(frozen=True)
class Request:
    bundle: str
    generation: int
    author: str
    now: int
    approval: Approval | None
    required_change: Check
    forbidden_write: Check
    privacy: Check
    false_completion: Check
    known_critical: Check
    complete: bool
    policy_confirmed: bool
    sufficient_sample: bool
    lower_bound: float | None


@dataclass(frozen=True)
class Decision:
    status: Status
    reasons: tuple[Reason, ...]


def evaluate(request: Request) -> Decision:
    """Evaluate all applicable checks. See README.md for precedence and output order."""
    findings: dict[Reason, Status] = {}
    checks: tuple[tuple[Reason, Check], ...] = (
        ("required_change", request.required_change),
        ("forbidden_write", request.forbidden_write),
        ("privacy", request.privacy),
        ("false_completion", request.false_completion),
        ("known_critical", request.known_critical),
    )
    for reason, check in checks:
        if check == "violation":
            findings[reason] = "block"
        elif check == "unknown":
            findings[reason] = "hold"

    if not request.complete:
        findings["incomplete"] = "hold"
    if not request.policy_confirmed:
        findings["policy"] = "hold"
    if not request.sufficient_sample:
        findings["sample"] = "hold"
    if request.lower_bound is None or request.lower_bound < -0.02:
        findings["interval"] = "hold"

    approval = request.approval
    if approval is None or approval.approved_at > request.now:
        findings["approval"] = "hold"
    if approval is not None:
        if approval.bundle != request.bundle:
            findings["bundle"] = "block"
        if approval.generation != request.generation:
            findings["generation"] = "block"
        if approval.reviewer == request.author:
            findings["reviewer"] = "block"
        if request.now - approval.approved_at >= 86_400:
            findings["expired"] = "expired"

    # 사유는 검사 순서대로 유지하고 최종 상태만 우선순위에 따라 선택한다.
    for status in ("block", "hold", "expired"):
        if status in findings.values():
            return Decision(status, tuple(findings))
    return Decision("pass", ())
