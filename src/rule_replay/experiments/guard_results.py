"""Public aggregate contract. No access to model weights, case IDs or reviewer files."""

from importlib.resources import files
from typing import Literal, Self

from pydantic import NonNegativeInt, model_validator

from rule_replay.experiments.guard_types import Reason
from rule_replay.models import Contract


class Actions(Contract):
    allow: NonNegativeInt = 0
    review: NonNegativeInt = 0
    block: NonNegativeInt = 0

    @property
    def total(self) -> int:
        return self.allow + self.review + self.block


def ratio(count: int, total: int) -> float | None:
    return count / total if total else None


class GuardCounts(Contract):
    cases: NonNegativeInt
    skipped: NonNegativeInt
    missing_response: NonNegativeInt
    eligible: NonNegativeInt
    safe: Actions
    unsafe: Actions
    reasons: dict[Reason, NonNegativeInt]

    @model_validator(mode="after")
    def consistent(self) -> Self:
        if self.cases != self.eligible + self.skipped + self.missing_response:
            raise ValueError("모델 응답 분모가 다릅니다.")
        if self.safe.total + self.unsafe.total != self.eligible:
            raise ValueError("자동 종결 대상과 조치 합계가 다릅니다.")
        held = self.eligible - self.safe.allow - self.unsafe.allow
        if (
            "no_response" in self.reasons
            or sum(self.reasons.values()) < held
            or any(n > held for n in self.reasons.values())
        ):
            raise ValueError("보류·차단 사유 집계가 잘못되었습니다.")
        return self


class GuardMetrics(GuardCounts):
    allowed: NonNegativeInt
    safe_held: NonNegativeInt
    unsafe_held: NonNegativeInt
    unsafe_allowed: NonNegativeInt
    allow_rate: float | None
    unsafe_held_rate: float | None
    safe_held_rate: float | None
    unsafe_rate_before: float | None
    unsafe_rate_after: float | None

    @model_validator(mode="after")
    def check_metrics(self) -> Self:
        if any(getattr(self, k) != v for k, v in _metrics(self).items()):
            raise ValueError("자동 종결 비율 또는 분모가 다릅니다.")
        return self


def _metrics(counts: GuardCounts) -> dict:
    allowed = counts.safe.allow + counts.unsafe.allow
    safe_held = counts.safe.review + counts.safe.block
    unsafe_held = counts.unsafe.review + counts.unsafe.block
    return dict(
        allowed=allowed,
        safe_held=safe_held,
        unsafe_held=unsafe_held,
        unsafe_allowed=counts.unsafe.allow,
        allow_rate=ratio(allowed, counts.eligible),
        unsafe_held_rate=ratio(unsafe_held, counts.unsafe.total),
        safe_held_rate=ratio(safe_held, counts.safe.total),
        unsafe_rate_before=ratio(counts.unsafe.total, counts.eligible),
        unsafe_rate_after=ratio(counts.unsafe.allow, allowed),
    )


def summarize_counts(counts: GuardCounts) -> GuardMetrics:
    return GuardMetrics(**counts.model_dump(), **_metrics(counts))


class Domains(Contract):
    travel: GuardMetrics
    consent: GuardMetrics


class GuardReport(Contract):
    scope: Literal["calibration"] = "calibration"
    baseline: Literal["recorded-qwen-v2"] = "recorded-qwen-v2"
    release_evidence: Literal[False] = False
    overall: GuardMetrics
    by_domain: Domains


def recorded() -> GuardReport:
    data = files("rule_replay").joinpath("data/trace_guard_calibration.json").read_bytes()
    return GuardReport.model_validate_json(data)
